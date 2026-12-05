import os
os.environ['LITELLM_LOG'] = 'WARNING'

import asyncio
import logging
from contextlib import asynccontextmanager
from typing import List, Optional, Literal

import hashlib
import json

from fastapi import FastAPI, Response, UploadFile, File, Request, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from i18n.middleware import LocaleMiddleware
from fastapi.responses import StreamingResponse
from starlette.middleware.gzip import GZipMiddleware
from pydantic import BaseModel

from database import init_db
from database.init_db import close_pool
from database.qdrant_utils import ensure_payload_indexes
from auth import register as auth_register
from auth.login import user_login
from auth.token import get_current_user
from rss import parser, schedule
from feed import add, remove, info, check_subscription
from interactions.interactions import like_article, dislike_article, view_article, read_article, bulk_view_articles, save_article, unsave_article
from intelligence.recommendations import get_recommendations, get_interacted_ids_except_view, invalidate_cache as invalidate_ranking_cache, invalidate_interaction_cache, _resolve_feed_filter as _resolve_rec_feed_filter
from intelligence.recents import get_recents
from intelligence.saved import get_saved
from intelligence.similar import get_similar_articles
from intelligence.cluster import get_cached_events, compute_weekly_events, set_cached_events, CLUSTER_LIMIT, load_events_from_db
from intelligence.cluster_store import build_reverse_index, set_cluster_index
from intelligence.affinity import (
    analyze_affinity,
    boost_affinity,
    remove_affinity_boost,
    reset_user_affinity,
    reset_user_algorithm,
    rank_user_terms,
    attach_cluster_affinity,
    boost_publisher,
    remove_publisher_boost,
    list_user_publishers,
)
from search.item.search_item import search_articles_by_text
from search.feed.search_feed_urls import feeds
from search.feed import search_feed_online
from post import load
from post import highlights as hl
from post import comments as cm
from utils.opml import opml_import, opml_export
from utils.profile_pack import pack_import, pack_export
from utils.export import user_export
from utils.regex_utils import validate_regex_pattern
from feed.following_structure.structure import following_structure, StructureRequest, list_subscriptions, get_folder_info
from feed.health import monitor_overview, tag_coverage as route_tag_coverage
from feed import fix as feed_fix
from mota import chat, article_resume

from arq import create_pool
from arq.connections import RedisSettings

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def db_verification():
    init_db.get_db()
    init_db.init_db()
    try:
        ensure_payload_indexes()
    except Exception as e:
        # Degrade instead of dying: MySQL-backed routes still serve, but
        # vector-dependent endpoints will fail loudly until Qdrant/embedding
        # init succeeds. The supervisor keeps the process alive so the API
        # can recover on the next request that retriggers model loading.
        logger.error("Qdrant/embedding initialisation failed — starting degraded: %s", e)


@asynccontextmanager
async def lifespan(app: FastAPI):
    db_verification()

    # Cross-process cache invalidation subscriber (daemon thread; no-op if
    # Redis is down or DISABLE_CACHE_BUS=1).
    from intelligence.cache_bus import start_cache_bus

    start_cache_bus()

    for attempt in range(5):
        try:
            app.state.arq = await create_pool(
                RedisSettings(
                    host=os.getenv("REDIS_HOST", "redis"),
                    port=int(os.getenv("REDIS_PORT", 6379))
                )
            )
            break
        except Exception as e:
            logger.warning("Redis connection attempt %d failed: %s", attempt + 1, e)
            if attempt == 4:
                logger.error("Could not connect to Redis after 5 attempts — continuing without Redis")
                app.state.arq = None
            await asyncio.sleep(3)

    yield

    if app.state.arq:
        await app.state.arq.close()
    close_pool()


app = FastAPI(lifespan=lifespan)

ALLOWED_ORIGINS = os.getenv(
    "ALLOWED_ORIGINS",
    "http://localhost:5173"
)

# Always include localhost:5173 so dev mode works regardless of .env overrides
DEFAULT_ORIGINS = {
	"http://localhost:5173",
	"http://localhost:4657",
	"http://localhost:5746",
	"http://localhost",
	"https://localhost",
	"capacitor://localhost",
	"https://localhost",
}
allowed = set(ALLOWED_ORIGINS.split(",")) | DEFAULT_ORIGINS

COOKIE_SECURE = os.getenv("COOKIE_SECURE", "false").lower() == "true"

app.add_middleware(GZipMiddleware, minimum_size=1000)
app.add_middleware(LocaleMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(allowed),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["*"],
)


def _etag_for(data) -> str:
    body = json.dumps(data, separators=(",", ":"), default=str).encode()
    return '"' + hashlib.sha256(body).hexdigest()[:32] + '"'

CACHE_HEADERS = {
    "recommendations": {"Cache-Control": "private, max-age=300, must-revalidate"},
    "recents": {"Cache-Control": "private, max-age=60, must-revalidate"},
    "saved": {"Cache-Control": "private, max-age=120, must-revalidate"},
    "events": {"Cache-Control": "private, max-age=600, must-revalidate"},
    "events_empty": {"Cache-Control": "no-store"},
    "subscriptions": {"Cache-Control": "private, max-age=300, must-revalidate"},
}

def _check_etag(request: Request, etag: str):
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers={"ETag": etag})
    return None


class UserData(BaseModel):
    username: str | None = None
    password: str
    email: str | None = None
    full_name: str | None = None


def _set_auth_cookie(response: Response, token: str):
    cookie_samesite = "none" if COOKIE_SECURE else "lax"
    response.set_cookie(
        key="token",
        value=token,
        httponly=True,
        samesite=cookie_samesite,
        secure=COOKIE_SECURE,
        path="/",
        max_age=int(os.getenv("COOKIE_MAX_AGE", str(7 * 24 * 60 * 60))),
    )


class FeedRequest(BaseModel):
    url: str


class FeedMonitorRecompute(BaseModel):
    feed_sha256: str | None = None


class FeedFixApply(BaseModel):
    new_url: str


class BoostRequest(BaseModel):
    term: str
    direction: Literal["positive", "negative"]
    # Signed click delta on the term's relative weight (e.g. +0.10 / −0.10).
    strength: float = 0.10


class RemoveBoostRequest(BaseModel):
    term: str
    direction: Literal["positive", "negative"]


class PublisherBoostRequest(BaseModel):
    feed_sha256: str
    direction: Literal["positive", "negative"]
    # Signed click delta on the publisher's boost weight (e.g. +0.10 / −0.10).
    strength: float = 0.10


class RemovePublisherBoostRequest(BaseModel):
    feed_sha256: str
    direction: Literal["positive", "negative"]


class ResetAlgorithmRequest(BaseModel):
    learned: bool = True
    boosts: bool = False
    publisher_counters: bool = False
    interaction_history: bool = False
    publisher_freq: bool = False
    publisher_boosts: bool = False


class ViewBatch(BaseModel):
    item_ids: List[str]


class ArticleInput(BaseModel):
    item_id: str = ""
    title: str = ""
    description: str = ""
    link: str = ""
    feed_title: str = ""
    pub_date: str = ""
    author: str = ""


class ChatRequest(BaseModel):
    message: str
    source_mode: Literal["local", "online", "mixed"] = "local"
    deep_reading: bool = False
    scope: Literal["mine", "all"] = "mine"
    folder_id: str | None = None
    feed_sha256: str | None = None
    session_id: int | None = None
    regenerate: bool = False
    articles: list[ArticleInput] = []


class SessionRenameRequest(BaseModel):
    title: str


class ChatClearRequest(BaseModel):
    session_id: int | None = None


class ChatTruncateRequest(BaseModel):
    session_id: int
    mode: Literal["edit", "regenerate"]
    content: str | None = None


class ResumeRequest(BaseModel):
    language: str = "auto"


class SummaryLanguageRequest(BaseModel):
    language: str = "auto"


class UnreadSettingsRequest(BaseModel):
    window_days: int = 30
    read_actions: List[str] = ["like", "dislike", "view", "read"]


class HighlightRequest(BaseModel):
    text: str
    color: str


@app.get("/api/settings/summary-language")
def settings_get_summary_language(user=Depends(get_current_user)):
    from mota import summary_language

    return {"language": summary_language.get_stored_language()}


@app.post("/api/settings/summary-language")
def settings_summary_language(body: SummaryLanguageRequest, user=Depends(get_current_user)):
    """Sync the (global) summary language preference for the cluster worker."""
    from mota import summary_language

    normalized = summary_language.normalize_language(body.language)
    ok = summary_language.set_stored_language(normalized)
    return {"status": "ok", "language": normalized, "synced": ok}


@app.get("/api/settings/unread")
def settings_get_unread(user=Depends(get_current_user)):
    from feed.unread import get_unread_prefs

    return get_unread_prefs(user["id"])


@app.post("/api/settings/unread")
def settings_post_unread(body: UnreadSettingsRequest, user=Depends(get_current_user)):
    """Persist the per-user unread-badge preferences (window + read actions)."""
    from feed.unread import set_unread_prefs

    return set_unread_prefs(user["id"], body.window_days, body.read_actions)


@app.get("/api/unread-counts")
def route_unread_counts(user=Depends(get_current_user)):
    """Unread article counts per subscribed feed (for the Followers badges)."""
    from feed.unread import get_unread_counts

    return get_unread_counts(user["id"])


@app.get("/api/version")
def api_version(user=Depends(get_current_user)):
    """Installed instance version + best-effort upstream release check."""
    from system.version import check_for_update

    return check_for_update()


@app.post("/api/register")
def register(x_user_data: UserData, response: Response):
    result = auth_register.user_register(x_user_data)
    if result.get("status") == "error":
        response.status_code = 409 if "already taken" in result.get("message", "") else 400
        return result
    if result.get("status") == "success":
        _set_auth_cookie(response, result["access_token"])
    return result


@app.post("/api/login")
def login(x_user_data: UserData, response: Response):
    result = user_login(x_user_data)
    if result.get("status") == "fail":
        response.status_code = 401
        return result
    if result.get("status") == "success":
        _set_auth_cookie(response, result["access_token"])
    return result


@app.post("/api/logout")
def logout(response: Response):
    cookie_samesite = "none" if COOKIE_SECURE else "lax"
    response.delete_cookie(
        key="token",
        httponly=True,
        samesite=cookie_samesite,
        secure=COOKIE_SECURE,
        path="/",
    )
    return {"status": "success"}


@app.get("/api/meu-perfil")
def meu_perfil(user: dict = Depends(get_current_user)):
    return {
        "mensagem": f"Olá {user['username']}!",
        "id_no_banco": user["id"],
        "email": user["email"],
        "nome completo": user["full_name"]
    }


@app.post("/api/feed-add")
def feed_add(feed_data: FeedRequest, user: dict = Depends(get_current_user)):
    url = str(feed_data.url).strip()
    if not url.startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="URL must start with http:// or https://")
    return add.subscribe(user, url)


@app.post("/api/feed-remove")
def feed_remove(feed_data: FeedRequest, user: dict = Depends(get_current_user)):
    return remove.unsubscribe(user, str(feed_data.url))

@app.get("/api/feed-subscription-check/{feed_sha256}")
def feed_subscription_check(feed_sha256: str, user: dict = Depends(get_current_user)):
    return check_subscription.user(user, feed_sha256)

@app.get("/api/list-subscriptions")
def route_list_subscriptions(request: Request, response: Response, user=Depends(get_current_user)):
    data = list_subscriptions(user["id"])
    etag = _etag_for(data)
    not_modified = _check_etag(request, etag)
    if not_modified:
        not_modified.headers.update(CACHE_HEADERS["subscriptions"])
        return not_modified
    response.headers.update(CACHE_HEADERS["subscriptions"])
    response.headers["ETag"] = etag
    return data


@app.get("/api/folder-info/{folder_id}")
def route_folder_info(folder_id: str, user=Depends(get_current_user)):
    return get_folder_info(folder_id, user["id"])


@app.get("/api/feed-info/{feed_sha256}")
def get_feed_info(feed_sha256: str, user=Depends(get_current_user)):
    return info.get_all(feed_sha256, user)


@app.post("/api/feed/parse-single")
def parse_single_feed(feed_data: FeedRequest, user: dict = Depends(get_current_user)):
    return parser.parse_and_save_feed(str(feed_data.url))


@app.post("/api/parse-user-all")
async def parse_user_all(request: Request, user: dict = Depends(get_current_user)):
    if request.app.state.arq:
        await request.app.state.arq.enqueue_job("parse_feeds_for_user", user["id"])
    else:
        asyncio.create_task(schedule.parse_user_all_async(user["id"]))
    return {"status": "accepted", "message": "Feed refresh started in background"}


@app.get("/api/feed-monitor")
async def feed_monitor(request: Request, user=Depends(get_current_user)):
    data = monitor_overview(user["id"])
    # Lazily self-heal stale/missing per-feed statistics. The fixed arq job id
    # dedupes concurrent requests (and throttles to ~once/hour via keep_result),
    # so opening the monitor is enough to populate stats without hammering Qdrant.
    data["refreshing"] = False
    if data.get("stale_stats", 0) > 0 and getattr(request.app.state, "arq", None):
        try:
            await request.app.state.arq.enqueue_job(
                "refresh_feed_stats", user_id=user["id"], _job_id="feed_stats_lazy_refresh"
            )
            data["refreshing"] = True
        except Exception:
            logger.warning("could not enqueue feed stats refresh", exc_info=True)
    return data


@app.get("/api/feed-monitor/tag-coverage")
def feed_monitor_tag_coverage(user=Depends(get_current_user)):
    return route_tag_coverage(user["id"])


@app.post("/api/feed-monitor/recompute")
def feed_monitor_recompute(body: FeedMonitorRecompute, user=Depends(get_current_user)):
    """Recompute posting stats inline for this user's feeds (or one feed)."""
    from feed.stats import compute_feed_stats
    from database.init_db import get_db as _get_db

    with _get_db() as conn:
        cursor = conn.cursor()
        try:
            if body.feed_sha256:
                cursor.execute(
                    "SELECT 1 FROM user_subscriptions WHERE user_id = %s AND feed_sha256 = %s",
                    (user["id"], body.feed_sha256),
                )
                if not cursor.fetchone():
                    raise HTTPException(status_code=404, detail="Feed not found in your subscriptions")
                hashes = [body.feed_sha256]
            else:
                cursor.execute(
                    "SELECT feed_sha256 FROM user_subscriptions WHERE user_id = %s",
                    (user["id"],),
                )
                hashes = [r[0] for r in cursor.fetchall()]
        finally:
            cursor.close()

    results = compute_feed_stats(hashes, user["id"])
    return {"status": "ok", "updated": len(results)}


@app.post("/api/feed-monitor/{feed_sha256}/fix/analyze")
async def feed_monitor_fix_analyze(feed_sha256: str, user=Depends(get_current_user)):
    """Diagnose a failing feed and return validated replacement-URL candidates."""
    return await feed_fix.analyze(feed_sha256, user["id"])


@app.post("/api/feed-monitor/{feed_sha256}/fix/apply")
async def feed_monitor_fix_apply(feed_sha256: str, body: FeedFixApply, request: Request, user=Depends(get_current_user)):
    """Apply a chosen replacement URL (delegates to edit_feed_url)."""
    result = await feed_fix.apply_new_url(body.new_url, feed_sha256, user, request)
    result["task"] = "fix_apply"
    return result


@app.post("/api/cluster/refresh")
async def cluster_refresh(request: Request, user: dict = Depends(get_current_user)):
    if request.app.state.arq:
        await request.app.state.arq.enqueue_job("refresh_weekly_events")
    else:
        events = await asyncio.to_thread(compute_weekly_events)
        if events:
            reverse_index, summaries = build_reverse_index(events)
            set_cluster_index(reverse_index, summaries)
    return {"status": "accepted", "message": "Cluster refresh started"}


@app.post("/api/load-text/{item_id}")
def load_text(item_id: str, user=Depends(get_current_user)):
    return load.get(user["id"], item_id)


@app.get("/api/highlights/{item_id}")
def get_highlights(item_id: str, user=Depends(get_current_user)):
    return {"highlights": hl.get_highlights(user["id"], item_id)}


@app.post("/api/highlights/{item_id}")
def create_highlight(item_id: str, body: HighlightRequest, user=Depends(get_current_user)):
    return hl.create_highlight(user["id"], item_id, body.text, body.color)


@app.delete("/api/highlights/{highlight_id}")
def delete_highlight(highlight_id: int, user=Depends(get_current_user)):
    return hl.delete_highlight(user["id"], highlight_id)


@app.get("/api/comments/{item_id}")
def get_comment(item_id: str, user=Depends(get_current_user)):
    comment = cm.get_comment(user["id"], item_id)
    return {"comment": comment}


class CommentRequest(BaseModel):
    content_md: str


@app.post("/api/comments/{item_id}")
def save_comment(item_id: str, body: CommentRequest, user=Depends(get_current_user)):
    return cm.save_comment(user["id"], item_id, body.content_md)


@app.delete("/api/comments/{item_id}")
def delete_comment(item_id: str, user=Depends(get_current_user)):
    return cm.delete_comment(user["id"], item_id)


def _invalidate_unread(user_id: int) -> None:
    """Best-effort drop of the user's unread counts cache after an interaction."""
    try:
        from feed.unread import invalidate_unread_cache

        invalidate_unread_cache(user_id)
    except Exception:
        pass


@app.post("/api/feed/{item_id}/like")
def like(item_id: str, user=Depends(get_current_user)):
    result = like_article(user["id"], item_id)
    _invalidate_unread(user["id"])
    return result


@app.post("/api/feed/{item_id}/dislike")
def dislike(item_id: str, user=Depends(get_current_user)):
    result = dislike_article(user["id"], item_id)
    _invalidate_unread(user["id"])
    return result


@app.post("/api/feed/{item_id}/view")
def view(item_id: str, user=Depends(get_current_user)):
    result = view_article(user["id"], item_id)
    _invalidate_unread(user["id"])
    return result


@app.post("/api/feed/{item_id}/read")
def read(item_id: str, user=Depends(get_current_user)):
    result = read_article(user["id"], item_id)
    _invalidate_unread(user["id"])
    return result


@app.post("/api/articles/views")
def bulk_view(batch: ViewBatch, user=Depends(get_current_user)):
    result = bulk_view_articles(user["id"], batch.item_ids)
    _invalidate_unread(user["id"])
    return result


@app.post("/api/feed/{item_id}/save")
def save(item_id: str, user=Depends(get_current_user)):
    result = save_article(user["id"], item_id)
    _invalidate_unread(user["id"])
    return result


@app.delete("/api/feed/{item_id}/save")
def unsave(item_id: str, user=Depends(get_current_user)):
    result = unsave_article(user["id"], item_id)
    _invalidate_unread(user["id"])
    return result


_SOURCE_PRIORITY = {"manual": 0, "ai": 1, "regex": 2, "feed": 3, "folder": 4, "inherited": 5}


def _tag_origin(child_names: dict[int, str], parent_of: dict[int, int | None], tag_id: int, direct_ids: set[int]) -> dict | None:
    """For an inherited row: which child tag provides the membership."""
    for d in direct_ids:
        chain = d
        while chain is not None:
            parent = parent_of.get(chain)
            if parent == tag_id:
                return {"tag_id": d, "name": child_names.get(d, "")}
            chain = parent
    return None


def _enrich_with_tags(items: list[dict], user_id: int) -> list[dict]:
    if not items:
        return items
    item_ids = [it.get("item_id", "") for it in items if it.get("item_id")]
    if not item_ids:
        return items
    from database.init_db import get_db
    from intelligence.tag_hierarchy import load_tag_tree
    with get_db() as conn:
        cursor = conn.cursor(dictionary=True)
        try:
            fmt = ",".join(["%s"] * len(item_ids))
            cursor.execute(
                f"SELECT at.item_id, at.source, at.confidence, "
                f"st.id AS tag_id, st.name, st.color "
                f"FROM article_tags at "
                f"JOIN smart_tags st ON st.id = at.tag_id "
                f"WHERE at.user_id = %s AND at.item_id IN ({fmt})",
                [user_id] + item_ids,
            )
            rows = cursor.fetchall()
            parent_of = load_tag_tree(conn, user_id)
        finally:
            cursor.close()
    tag_names = {row["tag_id"]: row["name"] for row in rows}
    tag_map: dict[str, dict[int, list[dict]]] = {}
    for row in rows:
        iid = row["item_id"]
        tag_map.setdefault(iid, {}).setdefault(row["tag_id"], []).append(row)
    for item in items:
        iid = item.get("item_id", "")
        entries: list[dict] = []
        grouped = tag_map.get(iid, {})
        direct_ids = {
            r["tag_id"]
            for tag_rows in grouped.values()
            for r in tag_rows if r["source"] != "inherited"
        }
        for tag_id, tag_rows in grouped.items():
            # One chip per tag: manual wins over auto rows; inherited rows only
            # exist without direct rows (they carry a `via` origin hint).
            best = min(tag_rows, key=lambda r: _SOURCE_PRIORITY.get(r["source"], 99))
            entry = {
                "tag_id": best["tag_id"],
                "name": best["name"],
                "color": best["color"],
                "source": best["source"],
            }
            if best["source"] == "inherited":
                origin = _tag_origin(tag_names, parent_of, tag_id, direct_ids)
                if origin:
                    entry["via"] = origin
            entries.append(entry)
        entries.sort(key=lambda e: e["name"].lower())
        item["tags"] = entries
    return items


def _item_ids_for_tag(user_id: int, tag_id: int) -> set[str] | None:
    if tag_id is None:
        return None
    from database.init_db import get_db
    from intelligence.tag_hierarchy import load_tag_tree, descendants_of
    with get_db() as conn:
        cursor = conn.cursor()
        try:
            # Hierarchy: filtering by a tag includes everything inherited from
            # its child tags (any depth).
            parent_of = load_tag_tree(conn, user_id)
            tag_ids = list(descendants_of(parent_of, tag_id) | {tag_id})
            fmt = ",".join(["%s"] * len(tag_ids))
            cursor.execute(
                f"SELECT item_id FROM article_tags "
                f"WHERE user_id = %s AND tag_id IN ({fmt})",
                [user_id] + tag_ids,
            )
            return {str(row[0]) for row in cursor.fetchall()}
        finally:
            cursor.close()


def _get_tagged_items(
    item_ids: list[str],
    page: int,
    limit: int,
    feed_filter: list[str] | None = None,
) -> list[dict]:
    if not item_ids:
        return []
    from intelligence.embeddings import get_qdrant_client, COLLECTION_NAME
    from intelligence.recents import _enrich_with_feed_metadata

    client = get_qdrant_client()
    points = client.retrieve(
        collection_name=COLLECTION_NAME,
        ids=item_ids,
        with_payload=True,
        with_vectors=False,
    )

    feed_set = set(feed_filter) if feed_filter is not None else None
    results: list[dict] = []
    for point in points:
        pid = str(point.id)
        if feed_set is not None and point.payload.get("feed_sha256") not in feed_set:
            continue
        item = point.payload.copy()
        item["item_id"] = pid
        item["relevance_score"] = 0.0
        results.append(item)

    results.sort(key=lambda x: x.get("pub_timestamp") or 0, reverse=True)

    start = page * limit
    end = start + limit
    page_items = results[start:end]

    _enrich_with_feed_metadata(page_items)
    return page_items


@app.get("/api/feed/recents")
def recents(request: Request, response: Response, user=Depends(get_current_user), limit: int = 20, max_days: int = 10, folder_id: Optional[str] = None, feed_sha256: Optional[str] = None, tag_id: Optional[int] = None, page: int = 0):
    tag_item_ids = _item_ids_for_tag(user["id"], tag_id)
    if tag_item_ids is not None:
        feed_filter = _resolve_rec_feed_filter(user["id"], folder_id, feed_sha256)
        if feed_filter is not None and len(feed_filter) == 0:
            data = []
        else:
            data = _get_tagged_items(list(tag_item_ids), page=page, limit=limit, feed_filter=feed_filter)
        data = _enrich_with_tags(data, user["id"])
    else:
        exclude_ids = get_interacted_ids_except_view(user["id"])
        data = get_recents(user["id"], limit, max_days, folder_id, feed_sha256, exclude_ids=exclude_ids)
        data = _enrich_with_tags(data, user["id"])
    etag = _etag_for(data)
    not_modified = _check_etag(request, etag)
    if not_modified:
        not_modified.headers.update(CACHE_HEADERS["recents"])
        return not_modified
    response.headers.update(CACHE_HEADERS["recents"])
    response.headers["ETag"] = etag
    return data


@app.get("/api/feed/saved")
def saved(request: Request, response: Response, user=Depends(get_current_user), limit: int = 20, page: int = 0, folder_id: Optional[str] = None, feed_sha256: Optional[str] = None, tag_id: Optional[int] = None):
    tag_item_ids = _item_ids_for_tag(user["id"], tag_id)
    if tag_item_ids is not None:
        feed_filter = _resolve_rec_feed_filter(user["id"], folder_id, feed_sha256)
        if feed_filter is not None and len(feed_filter) == 0:
            data = []
        else:
            data = _get_tagged_items(list(tag_item_ids), page=page, limit=limit, feed_filter=feed_filter)
        data = _enrich_with_tags(data, user["id"])
    else:
        data = get_saved(user["id"], limit=limit, page=page, folder_id=folder_id, feed_sha256=feed_sha256)
        data = _enrich_with_tags(data, user["id"])
    etag = _etag_for(data)
    not_modified = _check_etag(request, etag)
    if not_modified:
        not_modified.headers.update(CACHE_HEADERS["saved"])
        return not_modified
    response.headers.update(CACHE_HEADERS["saved"])
    response.headers["ETag"] = etag
    return data


@app.get("/api/feed/recommendations")
def recommend(
    request: Request, response: Response,
    user=Depends(get_current_user), limit: int = 20, folder_id: Optional[str] = None, feed_sha256: Optional[str] = None, page: int = 0, tag_id: Optional[int] = None,
    exclude_ids: Optional[str] = None, refresh: int = 0,
):
    tag_item_ids = _item_ids_for_tag(user["id"], tag_id)
    if tag_item_ids is not None:
        feed_filter = _resolve_rec_feed_filter(user["id"], folder_id, feed_sha256)
        if feed_filter is not None and len(feed_filter) == 0:
            data = []
        else:
            data = _get_tagged_items(list(tag_item_ids), page=page, limit=limit, feed_filter=feed_filter)
        data = _enrich_with_tags(data, user["id"])
    else:
        # On explicit reload, drop the ranking + interaction caches so the
        # algorithm recomputes from scratch with the latest affinities/views.
        if refresh:
            invalidate_ranking_cache(user["id"])
            invalidate_interaction_cache(user["id"])
        parsed_exclude: Optional[list[str]] = None
        if exclude_ids:
            parsed_exclude = [eid.strip() for eid in exclude_ids.split(",") if eid.strip()]
        data = get_recommendations(
            user["id"], page=page, limit=limit, folder_id=folder_id, feed_sha256=feed_sha256,
            exclude_ids=parsed_exclude,
        )
        data = _enrich_with_tags(data, user["id"])
    etag = _etag_for(data)
    not_modified = _check_etag(request, etag)
    if not_modified:
        not_modified.headers.update(CACHE_HEADERS["recommendations"])
        return not_modified
    response.headers.update(CACHE_HEADERS["recommendations"])
    response.headers["ETag"] = etag
    return data


@app.get("/api/articles/{item_id}/similar")
def similar(item_id: str, limit: int = 10, threshold: float = 0.0, user=Depends(get_current_user)):
    return get_similar_articles(item_id, limit, min_similarity=threshold)


@app.get("/api/search")
def search(query: str, limit: int = 10, threshold: float = 0.0, user=Depends(get_current_user)):
    data = search_articles_by_text(query, limit, min_similarity=threshold)
    data = _enrich_with_tags(data, user["id"])
    return data


@app.get("/api/discover")
async def discover_feeds(url: str, user=Depends(get_current_user)):
    found = await feeds(url, crawl_depth=1)
    if not found:
        found = await search_feed_online.discover_site_feeds_via_search(url)
    return {"feeds": found}


@app.get("/api/online-discover")
def online_discover_endpoint(query: str, user=Depends(get_current_user)):
    results = search_feed_online.discover_online(query)
    return {
        "best_match": results[0] if results else None,
        "candidates": results
    }


@app.post("/api/opml-import")
async def route_opml_import(
    request: Request,
    file: UploadFile = File(...),
    user: dict = Depends(get_current_user)
):
    MAX_OPML_SIZE = 1_000_000
    content = await file.read()
    if len(content) > MAX_OPML_SIZE:
        raise HTTPException(status_code=413, detail="File too large (max 1 MB)")
    if not content:
        raise HTTPException(status_code=400, detail="Empty file uploaded")

    result = await opml_import.receive(content, user)
    if result["imported"] > 0 and request.app.state.arq:
        await request.app.state.arq.enqueue_job("parse_feeds_for_user", user["id"])
    elif result["imported"] == 0:
        raise HTTPException(status_code=400, detail="No feeds found in OPML file")
    return result


@app.get("/api/opml-export")
async def route_opml_export(user: dict = Depends(get_current_user)):
    return opml_export.export(user)


@app.get("/api/export/user-data")
async def route_user_data_export(fmt: str = "json", user: dict = Depends(get_current_user)):
    return user_export.export(user, fmt)


@app.get("/api/profile-export")
async def route_profile_export(user: dict = Depends(get_current_user)):
    return pack_export.export(user)


@app.post("/api/profile-import")
async def route_profile_import(
    file: UploadFile = File(...),
    user: dict = Depends(get_current_user)
):
    MAX_PACK_SIZE = 2_000_000
    content = await file.read()
    if len(content) > MAX_PACK_SIZE:
        raise HTTPException(status_code=413, detail="File too large (max 2 MB)")
    if not content:
        raise HTTPException(status_code=400, detail="Empty file uploaded")
    return pack_import.receive(content, user)


@app.post("/api/following_structure/")
async def structure_route(body: StructureRequest, request: Request, user=Depends(get_current_user)):
    return await following_structure(body, user, request)


@app.get("/api/feed/events")
async def weekly_events(request: Request, response: Response, limit: int = CLUSTER_LIMIT, user=Depends(get_current_user)):
    arq_pool = request.app.state.arq

    def _apply_event_headers(events_count: int) -> dict:
        # Never let a temporarily-empty events payload be cached by any client
        # layer (browser HTTP cache or PWA runtime caches) — a stale "no
        # events" on screen is worse than one extra request.
        if events_count == 0:
            return CACHE_HEADERS["events_empty"]
        return CACHE_HEADERS["events"]

    async def _cache_and_return(events_list, cached_flag: bool):
        # Per-user enrichment (affinity % per cluster). Best-effort: any
        # failure just leaves the payload without the extra field.
        try:
            await asyncio.to_thread(attach_cluster_affinity, user["id"], events_list)
        except Exception as e:
            logger.warning("[EVENTS] Cluster affinity attach failed user=%s: %s", user.get("id"), e)
        payload = {"events": events_list[:limit], "total": len(events_list), "cached": cached_flag}
        headers = _apply_event_headers(len(payload["events"]))
        etag = _etag_for(payload)
        if len(events_list) > 0:
            not_modified = _check_etag(request, etag)
            if not_modified:
                not_modified.headers.update(headers)
                return not_modified
        response.headers.update(headers)
        response.headers["ETag"] = etag
        return payload

    try:
        if arq_pool:
            cached = await get_cached_events(arq_pool)
            if cached is not None:
                return await _cache_and_return(cached, True)
    except Exception as e:
        logger.warning("[CLUSTER] Redis indisponível ao ler cache: %s — trying DB", e)

    db_events = await asyncio.to_thread(load_events_from_db)
    if db_events:
        try:
            if arq_pool:
                await set_cached_events(arq_pool, db_events)
        except Exception as e:
            logger.warning("[CLUSTER] Redis indisponível ao salvar cache: %s", e)

        return await _cache_and_return(db_events, True)

    events = await asyncio.to_thread(compute_weekly_events, limit=limit)

    try:
        if arq_pool:
            await set_cached_events(arq_pool, events)
    except Exception as e:
        logger.warning("[CLUSTER] Redis indisponível ao salvar cache: %s — resultado não será cacheado", e)

    return await _cache_and_return(events, cached_flag=False)


@app.post("/api/chat")
def mota_chat(chat_request: ChatRequest, request: Request, user: dict = Depends(get_current_user)):
    logger.debug("Chat request from user %s", user.get("id"))

    # Request size validation
    if len(chat_request.articles) > 50:
        return Response(
            content='{"detail":"Too many articles (max 50)"}',
            status_code=413,
            media_type="application/json",
        )
    if len(chat_request.message) > 10000:
        return Response(
            content='{"detail":"Message too long (max 10000 chars)"}',
            status_code=413,
            media_type="application/json",
        )

    # Simple per-user rate limiting (20 messages/minute) via Redis
    user_id = user.get("id")
    if user_id:
        import time
        from mota import conversation as _conv
        from mota.chat_config import CHAT_DAILY_TOKEN_BUDGET
        client = _conv._get_client()
        if client:
            rate_key = f"mota:rate:{user_id}"
            try:
                count = client.incr(rate_key)
                if count == 1:
                    client.expire(rate_key, 60)
                if count > 20:
                    return Response(
                        content='{"detail":"Rate limit exceeded. Please wait a minute."}',
                        status_code=429,
                        media_type="application/json",
                    )
            except Exception:
                pass  # fail open if Redis is down

            # Daily soft token guardrail (approximate). Fail-open if Redis is down.
            if CHAT_DAILY_TOKEN_BUDGET > 0:
                try:
                    used = _conv.daily_tokens(user_id)
                    if used >= CHAT_DAILY_TOKEN_BUDGET:
                        return Response(
                            content='{"detail":"Daily chat token budget reached. The counter resets at midnight UTC."}',
                            status_code=429,
                            media_type="application/json",
                        )
                except Exception:
                    pass

    gen = chat.receive(chat_request, user)
    return StreamingResponse(
        gen,
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.post("/api/chat/clear")
def mota_chat_clear(payload: ChatClearRequest | None = None, user: dict = Depends(get_current_user)):
    from mota import conversation
    session_id = (payload.session_id if payload else None)
    success = conversation.clear(user["id"], session_id)
    return {"status": "ok" if success else "error"}


# ── Mota chat sessions ────────────────────────────────────────────────────────

@app.get("/api/chat/sessions")
def mota_sessions_list(user: dict = Depends(get_current_user)):
    """List the user's chat sessions, most recent interaction first (max 50)."""
    from mota import chat_sessions

    def _serialize(row: dict) -> dict:
        updated = row.get("updated_at")
        created = row.get("created_at")
        try:
            items = int(row.get("message_count") or 0)
        except Exception:
            items = 0
        return {
            "id": int(row["id"]),
            "title": row.get("title"),
            "fallback_title": row.get("fallback_title"),
            "message_count": items,
            "created_at": created.isoformat() if hasattr(created, "isoformat") else None,
            "updated_at": updated.isoformat() if hasattr(updated, "isoformat") else None,
        }

    rows = chat_sessions.list_sessions(user["id"])
    return {"sessions": [_serialize(r) for r in rows]}


@app.get("/api/chat/sessions/{session_id}/messages")
def mota_session_messages(session_id: int, user: dict = Depends(get_current_user)):
    """Full turn history for one user-owned session (resume)."""
    from mota import chat_sessions

    if not chat_sessions.session_exists(user["id"], session_id):
        raise HTTPException(status_code=404, detail="Session not found")
    messages = chat_sessions.get_messages(user["id"], session_id)
    return {"session_id": session_id, "messages": messages}


@app.patch("/api/chat/sessions/{session_id}")
def mota_session_rename(
    session_id: int,
    payload: SessionRenameRequest,
    user: dict = Depends(get_current_user),
):
    """Rename a session (overrides the AI-generated title)."""
    from mota import chat_sessions

    if not payload.title or not payload.title.strip():
        raise HTTPException(status_code=422, detail="Title must not be empty")
    if len(payload.title) > 120:
        raise HTTPException(status_code=422, detail="Title too long (max 120 chars)")
    ok = chat_sessions.rename_session(user["id"], session_id, payload.title)
    if not ok:
        raise HTTPException(status_code=404, detail="Session not found")
    return {"status": "ok"}


@app.delete("/api/chat/sessions/{session_id}")
def mota_session_delete(session_id: int, user: dict = Depends(get_current_user)):
    """Delete a session and its messages (cascades)."""
    from mota import chat_sessions, conversation

    ok = chat_sessions.delete_session(user["id"], session_id)
    if ok:
        conversation.clear(user["id"], session_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Session not found")
    return {"status": "ok"}


@app.post("/api/chat/truncate")
def mota_chat_truncate(payload: ChatTruncateRequest, user: dict = Depends(get_current_user)):
    """Roll a session back: 'edit' drops a user message (+follow-ups) so it can
    be re-sent rewritten; 'regenerate' drops the last assistant answer so the
    same turn is re-run. Redis hot cache is cleared so history re-hydrates."""
    from mota import chat_sessions, conversation

    user_id = user["id"]
    if not payload.mode:
        raise HTTPException(status_code=422, detail="mode is required")
    if payload.mode == "edit":
        if not payload.content or not payload.content.strip():
            raise HTTPException(status_code=422, detail="content is required for edit")
        msg_id = chat_sessions.find_last_message_id(
            user_id, payload.session_id, "user", payload.content
        )
        if msg_id is None:
            raise HTTPException(status_code=404, detail="Message not found")
    else:
        msg_id = chat_sessions.find_last_message_id(
            user_id, payload.session_id, "assistant"
        )
        if msg_id is None:
            raise HTTPException(status_code=404, detail="No assistant message found")
    ok = chat_sessions.truncate_from(user_id, payload.session_id, msg_id)
    if not ok:
        raise HTTPException(status_code=500, detail="Truncate failed")
    conversation.clear(user_id, payload.session_id)
    session = chat_sessions.get_session(user_id, payload.session_id)
    return {
        "status": "ok",
        "message_count": int((session or {}).get("message_count") or 0),
    }


@app.post("/api/mota/resume/{item_id}")
def mota_resume(item_id: str, resume_request: ResumeRequest = None, user=Depends(get_current_user)):
    gen = article_resume.get(
        item_id, user,
        language=resume_request.language if resume_request else "auto",
    )
    return StreamingResponse(
        gen,
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        }
    )


@app.get("/api/affinity/analyze")
def route_analyze_affinity(term: str, user: dict = Depends(get_current_user)):
    if not term or not term.strip():
        raise HTTPException(status_code=400, detail="O parâmetro 'term' é obrigatório.")
    if len(term) > 512:
        raise HTTPException(status_code=400, detail="O termo não pode ultrapassar 512 caracteres.")
    return analyze_affinity(user["id"], term.strip())


@app.post('/api/affinity/boost')
def api_boost(body: BoostRequest, user: dict = Depends(get_current_user)):
    return boost_affinity(user["id"], body.term, body.direction, body.strength)


@app.delete('/api/affinity/boost')
def api_remove_boost(body: RemoveBoostRequest, user: dict = Depends(get_current_user)):
    return remove_affinity_boost(user["id"], body.term, body.direction)


@app.post("/api/affinity/reset")
def api_reset_affinity(user: dict = Depends(get_current_user)):
    """Revert every manual boost for the user and re-NULL the affinity vectors."""
    return reset_user_affinity(user["id"])


@app.post("/api/affinity/reset-algorithm")
def api_reset_algorithm(body: ResetAlgorithmRequest, user: dict = Depends(get_current_user)):
    """Full algorithm wipe: clear the parts of the user preference profile the body selects."""
    return reset_user_algorithm(
        user["id"],
        learned=body.learned,
        boosts=body.boosts,
        publisher_counters=body.publisher_counters,
        interaction_history=body.interaction_history,
        publisher_freq=body.publisher_freq,
        publisher_boosts=body.publisher_boosts,
    )


@app.get("/api/affinity/terms")
def api_rank_affinity_terms(limit: int = 15, user: dict = Depends(get_current_user)):
    return rank_user_terms(user["id"], limit)


@app.get("/api/affinity/publishers")
def api_list_publisher_boosts(limit: int = 100, user: dict = Depends(get_current_user)):
    """Followed publishers annotated with manual boost weights + learned counters."""
    return list_user_publishers(user["id"], limit)


@app.post("/api/affinity/publisher-boost")
def api_boost_publisher(body: PublisherBoostRequest, user: dict = Depends(get_current_user)):
    return boost_publisher(user["id"], body.feed_sha256, body.direction, body.strength)


@app.delete("/api/affinity/publisher-boost")
def api_remove_publisher_boost(body: RemovePublisherBoostRequest, user: dict = Depends(get_current_user)):
    return remove_publisher_boost(user["id"], body.feed_sha256, body.direction)


# ── Smart Tags ────────────────────────────────────────────────────────────────

class TagCreate(BaseModel):
    name: str = ""
    color: str | None = None
    parent_tag_id: int | None = None
    feed_scope: list[str] | None = None
    folder_scope: list[str] | None = None
    regex_pattern: str | None = None
    regex_flags: str | None = None
    ai_include_terms: list[str] | None = None
    ai_exclude_terms: list[str] | None = None
    ai_threshold: float = 0.65
    ai_negate_threshold: float | None = None
    ai_reinforcement_enabled: bool = True
    enabled_layers: list[str] | None = None


class TagUpdate(BaseModel):
    name: str | None = None
    color: str | None = None
    parent_tag_id: int | None = None
    feed_scope: list[str] | None = None
    folder_scope: list[str] | None = None
    regex_pattern: str | None = None
    regex_flags: str | None = None
    ai_include_terms: list[str] | None = None
    ai_exclude_terms: list[str] | None = None
    ai_threshold: float | None = None
    ai_negate_threshold: float | None = None
    ai_reinforcement_enabled: bool | None = None
    enabled_layers: list[str] | None = None


class ManualTagRequest(BaseModel):
    tag_id: int
    item_id: str


class BulkTagRequest(BaseModel):
    tag_id: int
    item_ids: list[str]


def _parse_json_list(val) -> list:
    """Best-effort parse of a JSON-encoded list column (None-safe)."""
    if val is None:
        return []
    if isinstance(val, list):
        return val
    try:
        parsed = json.loads(val)
        return parsed if isinstance(parsed, list) else []
    except (TypeError, ValueError):
        return []


# Tag fields whose edits change classification output — editing any of them
# triggers a background re-evaluation of the user's smart tags.
_CLASSIFICATION_FIELDS = {
    "enabled_layers", "feed_scope", "folder_scope", "regex_pattern",
    "regex_flags", "ai_include_terms", "ai_exclude_terms", "ai_threshold",
    "ai_negate_threshold", "ai_reinforcement_enabled", "parent_tag_id",
}


def _tag_ai_ready(row: dict) -> bool:
    """The AI layer only runs for tags that have include terms to seed/refresh
    the centroid (reinforcement alone never matches without them)."""
    return ("ai" in (row.get("enabled_layers") or "").split(",")
            and bool(_parse_json_list(row.get("ai_include_terms"))))


def _validate_tag_parent(conn, user_id: int, tag_id: int | None, parent_tag_id: int | None) -> None:
    """Parent must exist, belong to the user, and not create a cycle."""
    if parent_tag_id is None:
        return  # clearing the parent is always allowed
    from intelligence.tag_hierarchy import load_tag_tree, would_create_cycle
    cursor = conn.cursor()
    try:
        cursor.execute(
            "SELECT id FROM smart_tags WHERE id = %s AND user_id = %s",
            (parent_tag_id, user_id),
        )
        if not cursor.fetchone():
            raise HTTPException(status_code=400, detail="Parent tag not found")
        if tag_id is not None:
            parent_of = load_tag_tree(conn, user_id)
            if would_create_cycle(parent_of, tag_id, parent_tag_id):
                raise HTTPException(
                    status_code=400,
                    detail="Parent tag cannot be a descendant of the tag",
                )
    finally:
        cursor.close()


@app.get("/api/tags")
def list_tags(user: dict = Depends(get_current_user)):
    from database.init_db import get_db
    with get_db() as conn:
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute(
                "SELECT st.id, st.name, st.color, st.parent_tag_id, "
                "p.name AS parent_name, "
                "st.feed_scope, st.folder_scope, "
                "st.regex_pattern, st.regex_flags, st.ai_include_terms, st.ai_exclude_terms, "
                "st.ai_threshold, st.ai_negate_threshold, st.ai_reinforcement_enabled, "
                "st.enabled_layers, st.centroid_manual_count, st.created_at, st.updated_at "
                "FROM smart_tags st "
                "LEFT JOIN smart_tags p ON p.id = st.parent_tag_id "
                "WHERE st.user_id = %s ORDER BY st.name",
                (user["id"],),
            )
            tags = cursor.fetchall()
            cursor.execute(
                "SELECT tag_id, COUNT(DISTINCT item_id) AS n "
                "FROM article_tags WHERE user_id = %s GROUP BY tag_id",
                (user["id"],),
            )
            counts = {r["tag_id"]: r["n"] for r in cursor.fetchall()}
            for t in tags:
                t["article_count"] = counts.get(t["id"], 0)
                t["ai_ready"] = _tag_ai_ready(t)
            return {"tags": tags}
        finally:
            cursor.close()


def _generate_unique_tag_name(cursor, user_id: int, exclude_tag_id: int | None = None) -> str:
    """Fallback display name for tags created/renamed without a name.

    Names must stay unique per user (uq_user_tag_name), so empty or
    clashing names get "New tag", "New tag 2", …
    """
    cursor.execute(
        "SELECT id, name FROM smart_tags WHERE user_id = %s",
        (user_id,),
    )
    taken = {r[1] for r in cursor.fetchall() if r[0] != exclude_tag_id}
    base = "New tag"
    if base not in taken:
        return base
    i = 2
    while f"{base} {i}" in taken:
        i += 1
    return f"{base} {i}"


@app.post("/api/tags")
async def create_tag(body: TagCreate, request: Request, user: dict = Depends(get_current_user)):
    from database.init_db import get_db
    if body.regex_pattern:
        valid, err = validate_regex_pattern(body.regex_pattern)
        if not valid:
            raise HTTPException(status_code=400, detail=f"Invalid regex: {err}")

    with get_db() as conn:
        cursor = conn.cursor(dictionary=True)
        try:
            import json
            if body.parent_tag_id is not None:
                _validate_tag_parent(conn, user["id"], None, body.parent_tag_id)
            name = (body.name or "").strip() or _generate_unique_tag_name(cursor, user["id"])
            cursor.execute(
                "INSERT INTO smart_tags "
                "(user_id, name, color, parent_tag_id, feed_scope, folder_scope, "
                "regex_pattern, regex_flags, ai_include_terms, ai_exclude_terms, "
                "ai_threshold, ai_negate_threshold, ai_reinforcement_enabled, enabled_layers) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (
                    user["id"], name, body.color, body.parent_tag_id,
                    json.dumps(body.feed_scope) if body.feed_scope else None,
                    json.dumps(body.folder_scope) if body.folder_scope else None,
                    body.regex_pattern, body.regex_flags,
                    json.dumps(body.ai_include_terms) if body.ai_include_terms else None,
                    json.dumps(body.ai_exclude_terms) if body.ai_exclude_terms else None,
                    body.ai_threshold, body.ai_negate_threshold,
                    1 if body.ai_reinforcement_enabled else 0,
                    ",".join(body.enabled_layers) if body.enabled_layers else None,
                ),
            )
            conn.commit()
            tag_id = cursor.lastrowid
            # A new tag with auto layers configured classifies immediately.
            if request.app.state.arq and (set(body.enabled_layers or []) - {"manual"}):
                try:
                    await request.app.state.arq.enqueue_job("refresh_auto_tags")
                except Exception:
                    pass
            cursor.execute(
                "SELECT id, name, color, parent_tag_id, feed_scope, folder_scope, "
                "regex_pattern, regex_flags, ai_include_terms, ai_exclude_terms, "
                "ai_threshold, ai_negate_threshold, ai_reinforcement_enabled, "
                "enabled_layers, centroid_manual_count, created_at, updated_at "
                "FROM smart_tags WHERE id = %s", (tag_id,),
            )
            return {"status": "success", "tag": cursor.fetchone()}
        except Exception as e:
            conn.rollback()
            if "Duplicate entry" in str(e):
                raise HTTPException(status_code=409, detail="Tag name already exists")
            raise
        finally:
            cursor.close()


@app.put("/api/tags/{tag_id}")
async def update_tag(tag_id: int, body: TagUpdate, request: Request, user: dict = Depends(get_current_user)):
    from database.init_db import get_db
    from database.qdrant_utils import delete_tag_phrase
    if body.regex_pattern:
        valid, err = validate_regex_pattern(body.regex_pattern)
        if not valid:
            raise HTTPException(status_code=400, detail=f"Invalid regex: {err}")

    updates = []
    params = []
    import json
    reset_centroid = False
    evaluation_needed = False
    for field, value in body.model_dump(exclude_unset=True).items():
        if field in _CLASSIFICATION_FIELDS:
            evaluation_needed = True
        if field == "enabled_layers" and isinstance(value, list):
            updates.append("enabled_layers = %s")
            params.append(",".join(value))
        elif field in ("feed_scope", "folder_scope", "ai_include_terms", "ai_exclude_terms") and isinstance(value, list):
            updates.append(f"{field} = %s")
            params.append(json.dumps(value))
            if field in ("ai_include_terms", "ai_exclude_terms"):
                reset_centroid = True
        elif field == "ai_reinforcement_enabled":
            updates.append("ai_reinforcement_enabled = %s")
            params.append(1 if value else 0)
        elif field == "parent_tag_id":
            with get_db() as conn:
                _validate_tag_parent(conn, user["id"], tag_id, value)
            updates.append("parent_tag_id = %s")
            params.append(value)
        elif field == "name":
            name = (value or "").strip()
            if not name:
                with get_db() as conn:
                    cursor = conn.cursor()
                    try:
                        name = _generate_unique_tag_name(cursor, user["id"], exclude_tag_id=tag_id)
                    finally:
                        cursor.close()
            updates.append("name = %s")
            params.append(name)
        else:
            updates.append(f"{field} = %s")
            params.append(value)

    if not updates:
        raise HTTPException(status_code=400, detail="No fields to update")

    if reset_centroid:
        updates.append("centroid_vector = NULL")
        updates.append("centroid_manual_count = 0")

    params.append(user["id"])
    params.append(tag_id)

    with get_db() as conn:
        cursor = conn.cursor(dictionary=True)
        try:
            try:
                cursor.execute(
                    f"UPDATE smart_tags SET {', '.join(updates)} "
                    f"WHERE user_id = %s AND id = %s", params,
                )
            except Exception as e:
                if "Duplicate entry" in str(e):
                    raise HTTPException(status_code=409, detail="Tag name already exists")
                raise
            if cursor.rowcount == 0:
                raise HTTPException(status_code=404, detail="Tag not found")
            conn.commit()
            if reset_centroid:
                try:
                    delete_tag_phrase(tag_id)
                except Exception:
                    pass
            # Re-classify in the background whenever a classification-relevant
            # field changed (layers, scope, regex, thresholds, terms, parent) —
            # without this, edits would only apply on the next cron/refresh.
            if evaluation_needed and request.app.state.arq:
                try:
                    await request.app.state.arq.enqueue_job("refresh_auto_tags")
                except Exception:
                    pass
            cursor.execute(
                "SELECT id, name, color, parent_tag_id, feed_scope, folder_scope, "
                "regex_pattern, regex_flags, ai_include_terms, ai_exclude_terms, "
                "ai_threshold, ai_negate_threshold, ai_reinforcement_enabled, "
                "enabled_layers, centroid_manual_count, created_at, updated_at "
                "FROM smart_tags WHERE id = %s", (tag_id,),
            )
            row = cursor.fetchone()
            if row is not None:
                row["ai_ready"] = _tag_ai_ready(row)
            return {"status": "success", "tag": row}
        finally:
            cursor.close()


@app.post("/api/tags/assign")
def assign_manual_tag(body: ManualTagRequest, user: dict = Depends(get_current_user)):
    from database.init_db import get_db
    with get_db() as conn:
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute(
                "SELECT id FROM smart_tags WHERE id = %s AND user_id = %s",
                (body.tag_id, user["id"]),
            )
            if not cursor.fetchone():
                raise HTTPException(status_code=404, detail="Tag not found")
            cursor.execute(
                "INSERT IGNORE INTO article_tags "
                "(user_id, item_id, tag_id, source) VALUES (%s, %s, %s, 'manual')",
                (user["id"], body.item_id, body.tag_id),
            )
            conn.commit()
            from intelligence.tag_hierarchy import sync_item_inheritance
            sync_item_inheritance(user["id"], [body.item_id])
            return {"status": "success"}
        finally:
            cursor.close()


@app.delete("/api/tags/assign")
def unassign_manual_tag(body: ManualTagRequest, user: dict = Depends(get_current_user)):
    from database.init_db import get_db
    with get_db() as conn:
        cursor = conn.cursor()
        try:
            cursor.execute(
                "DELETE FROM article_tags "
                "WHERE user_id = %s AND item_id = %s AND tag_id = %s AND source = 'manual'",
                (user["id"], body.item_id, body.tag_id),
            )
            conn.commit()
            from intelligence.tag_hierarchy import sync_item_inheritance
            sync_item_inheritance(user["id"], [body.item_id])
            return {"status": "success", "removed": cursor.rowcount}
        finally:
            cursor.close()


@app.post("/api/tags/assign-bulk")
def assign_bulk_tags(body: BulkTagRequest, user: dict = Depends(get_current_user)):
    from database.init_db import get_db
    with get_db() as conn:
        cursor = conn.cursor()
        try:
            cursor.execute(
                "SELECT id FROM smart_tags WHERE id = %s AND user_id = %s",
                (body.tag_id, user["id"]),
            )
            if not cursor.fetchone():
                raise HTTPException(status_code=404, detail="Tag not found")
            rows = [(user["id"], item_id, body.tag_id, "manual") for item_id in body.item_ids]
            cursor.executemany(
                "INSERT IGNORE INTO article_tags "
                "(user_id, item_id, tag_id, source) VALUES (%s, %s, %s, 'manual')",
                rows,
            )
            conn.commit()
            from intelligence.tag_hierarchy import sync_item_inheritance
            sync_item_inheritance(user["id"], body.item_ids)
            return {"status": "success", "assigned": cursor.rowcount}
        finally:
            cursor.close()


@app.delete("/api/tags/{tag_id}")
def delete_tag(tag_id: int, user: dict = Depends(get_current_user)):
    from database.init_db import get_db
    from database.qdrant_utils import delete_tag_phrase
    with get_db() as conn:
        cursor = conn.cursor()
        try:
            cursor.execute(
                "DELETE FROM smart_tags WHERE user_id = %s AND id = %s",
                (user["id"], tag_id),
            )
            if cursor.rowcount == 0:
                raise HTTPException(status_code=404, detail="Tag not found")
            conn.commit()
            delete_tag_phrase(tag_id)
            return {"status": "success", "deleted": tag_id}
        finally:
            cursor.close()


@app.get("/api/tags/article/{item_id}")
def article_tags(item_id: str, user: dict = Depends(get_current_user)):
    from database.init_db import get_db
    from intelligence.tag_hierarchy import load_tag_tree
    with get_db() as conn:
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute(
                "SELECT at.tag_id, at.source, at.confidence, st.name, st.color "
                "FROM article_tags at "
                "INNER JOIN smart_tags st ON st.id = at.tag_id "
                "WHERE at.user_id = %s AND at.item_id = %s "
                "ORDER BY st.name",
                (user["id"], item_id),
            )
            rows = cursor.fetchall()
            parent_of = load_tag_tree(conn, user["id"])
            grouped: dict[int, list[dict]] = {}
            for row in rows:
                grouped.setdefault(row["tag_id"], []).append(row)
            direct_ids = {
                r["tag_id"] for trs in grouped.values() for r in trs
                if r["source"] != "inherited"
            }
            tag_names = {row["tag_id"]: row["name"] for row in rows}
            tags = []
            for tag_rows in grouped.values():
                best = min(tag_rows, key=lambda r: _SOURCE_PRIORITY.get(r["source"], 99))
                if best["source"] == "inherited":
                    origin = _tag_origin(tag_names, parent_of, best["tag_id"], direct_ids)
                    if origin:
                        best["via"] = origin
                tags.append(best)
            return {"tags": tags}
        finally:
            cursor.close()


@app.post("/api/tags/evaluate")
async def trigger_tag_evaluation(request: Request, user: dict = Depends(get_current_user)):
    if not request.app.state.arq:
        raise HTTPException(status_code=503, detail="Worker not available")
    await request.app.state.arq.enqueue_job("refresh_auto_tags")
    return {"status": "accepted", "message": "Tag evaluation queued"}
