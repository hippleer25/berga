<script lang="ts">
 import { onMount } from 'svelte';
 import { page } from '$app/stores';
    import { goto } from '$app/navigation';
    import PostCard from '$lib/components/PostCard.svelte';
    import FollowFeedModal from '$lib/components/FollowFeedModal.svelte';
    import { Search, ArrowLeft } from '@lucide/svelte';
    import { t } from 'svelte-i18n';
import { get } from 'svelte/store';
    import { apiFetch } from '$lib/api';
    import { syncFeedItemTags, type TagRef } from '$lib/utils/syncFeedTags';
    import { subscriptionChanged } from '$lib/stores/subscription';
    import ScreenShell from '$lib/components/ScreenShell.svelte';
    import { closeScreen } from '$lib/utils/screenStack';
    import { selectionMode, selectedPosts } from '$lib/stores/swipe';

type Tab = 'articles' | 'feeds';

    // ── Tab state ──────────────────────────────────────────────────────────
    let activeTab = $state<Tab>('articles');

    // ── Search state ───────────────────────────────────────────────────────
    let searchQuery = $state(decodeURIComponent($page.params.query ?? ''));

    // ── Articles state ─────────────────────────────────────────────────────
    let articleResults = $state<any[]>([]);
    let articleLoading = $state(false);
    let articleError   = $state('');

    // ── User tags ──────────────────────────────────────────────────────────
    let tagList = $state<Array<{ id: number; name: string; color?: string }>>([]);

    // ── Followed feeds state ───────────────────────────────────────────────
    interface SubscribedFeed {
        feed_sha256: string;
        url: string;
        title: string;
        icon: string | null;
    }
    let subscriptions = $state<SubscribedFeed[]>([]);
    let subsLoading = $state(false);

    // ── Modal state ────────────────────────────────────────────────────────
    let modalFeed = $state<{ title: string; url: string } | null>(null);

    // ── Helpers ────────────────────────────────────────────────────────────
    function normalizeResult(item: any) {
        return {
            ...item,
            relevance_score: item.similarty_score ?? item.relevance_score
        };
    }

    async function loadUserTags() {
        try {
            const res = await apiFetch('/api/tags', { credentials: 'include' });
            if (res.ok) {
                const data = await res.json();
                tagList = data.tags ?? [];
            }
        } catch { /* non-critical */ }
    }

    function handleTagChange(payload: { item_id: string; tag_id: number; action: 'assign' | 'unassign'; tag?: TagRef }) {
        articleResults = syncFeedItemTags(articleResults, payload.item_id, payload.tag_id, payload.action, payload.tag);
    }

    // ── Multi-select (shared with the global selection bar in HomeTab) ─────
    function handleToggleSelect(item: any) {
        selectedPosts.update(current => {
            const idx = current.findIndex((p: any) => p.item_id === item.item_id);
            if (idx >= 0) {
                const next = [...current.slice(0, idx), ...current.slice(idx + 1)];
                if (next.length === 0) selectionMode.set(false);
                return next;
            } else {
                if (!get(selectionMode)) selectionMode.set(true);
                return [...current, item];
            }
        });
    }

    // Leaving the screen ends selection so state never leaks into the feeds.
    onMount(() => () => {
        selectedPosts.set([]);
        selectionMode.set(false);
    });

    onMount(loadUserTags);

    // Followed feeds matching the query (case-insensitive substring on title/url)
    let matchedSubs = $derived.by(() => {
        const q = decodeURIComponent($page.params.query ?? '').trim().toLowerCase();
        if (!q) return [];
        return subscriptions.filter(
            (f) => f.title.toLowerCase().includes(q) || f.url.toLowerCase().includes(q)
        );
    });

    async function loadSubscriptions() {
        subsLoading = true;
        try {
            const res = await apiFetch('/api/list-subscriptions', { credentials: 'include' });
            if (res.status === 401) { window.location.replace('/'); return; }
            if (res.ok) {
                const data = await res.json();
                subscriptions = (data.feeds ?? []).map((f: any) => ({
                    feed_sha256: f.feed_sha256 ?? '',
                    url: f.url ?? '',
                    title: f.title || f.url || '',
                    icon: f.icon ?? null
                }));
            }
        } catch { /* non-critical */ }
        subsLoading = false;
    }

    // Reload subscriptions after a feed is followed elsewhere (e.g. the modal)
    onMount(() => {
        const unsub = subscriptionChanged.subscribe((n) => {
            if (n === 0) return; // initial store value, not an actual change
            loadSubscriptions();
        });
        return unsub;
    });

    // ── Lifecycle ──────────────────────────────────────────────────────────
$effect(() => {
        const query = decodeURIComponent($page.params.query ?? '');
        searchQuery = query; // Atualiza o input se a URL mudar
        if (query) {
            runArticleSearch(query);
            loadSubscriptions();
        }
    });

    // ── Search functions ───────────────────────────────────────────────────
    function handleSearch(e: Event) {
        e.preventDefault();
        const q = searchQuery.trim();
        if (q) goto(`/s/${encodeURIComponent(q)}`);
    }

    async function runArticleSearch(query: string) {
        articleLoading = true;
        articleError   = '';
        articleResults = [];
        try {
            // Using relative path to the API
const res = await apiFetch(
      `/api/search?limit=10&threshold=0.6&query=${encodeURIComponent(query)}`,
      { credentials: 'include' }
    );
            if (res.status === 401) { window.location.replace('/'); return; }
            if (!res.ok) throw new Error(`${get(t)('search.searchFailed')} (${res.status})`);
            const raw = await res.json();
            articleResults = raw.map(normalizeResult);
        } catch (err: any) {
            articleError = err.message || get(t)('search.searchFailed');
        }
        articleLoading = false;
    }

        // ── Modal functions ────────────────────────────────────────────────────
    // Opens the standard follow-feed modal in search mode (same flow as
    // FollowersTab → Add feed → search by name)
    function openSearchModal() {
        modalFeed = { title: searchQuery.trim(), url: '' };
    }    function closeModal() {
        modalFeed = null;
}
</script>

<ScreenShell>
<div class="page-root">
    <div class="main-content">

        <!-- ── Header & Search ──────────────────────────── -->
        <header class="page-header">
            <div class="search-row">
                <button
                    class="back-btn"
                    onclick={() => closeScreen()}
                    title="{$t('article.backToFeed')}"
                    aria-label="{$t('article.backToFeed')}"
                >
                    <ArrowLeft size={18} />
                </button>
                <form class="search-form" onsubmit={handleSearch}>
                    <div class="search-wrap">
                        <input
                            class="search-input"
                            type="search"
                            placeholder="{$t('searchtab.placeholder', { default: 'Search posts, feeds, or topics...' })}"
                            bind:value={searchQuery}
                            autocomplete="off"
                            autocorrect="off"
                            spellcheck="false"
                        />
                        <Search size={18} class="search-icon" />
                    </div>
                </form>
            </div>
        </header>

        <!-- Tab bar -->
        <!-- svelte-ignore a11y_no_static_element_interactions -->
        <div class="tab-bar" ontouchstart={(e) => e.stopPropagation()} ontouchmove={(e) => e.stopPropagation()} ontouchend={(e) => e.stopPropagation()}>
            <div class="mode-pill" role="group" aria-label="Search tabs">
                <button
                    class="mode-btn"
                    class:active={activeTab === 'articles'}
                    onclick={() => (activeTab = 'articles')}
                    aria-pressed={activeTab === 'articles'}
                >
                    <span>{$t('search.articles')}</span>
                </button>
                <button
                    class="mode-btn"
                    class:active={activeTab === 'feeds'}
                    onclick={() => (activeTab = 'feeds')}
                    aria-pressed={activeTab === 'feeds'}
                >
                    <span>{$t('search.feeds')}</span>
                </button>
            </div>

            {#if activeTab === 'articles' && !articleLoading && !articleError && articleResults.length > 0}
                <p class="results-meta">
                    {articleResults.length} {articleResults.length !== 1 ? $t('search.results') : $t('search.result')} {$t('search.for')}
                    <span class="query-label">"{decodeURIComponent($page.params.query ?? '')}"</span>
                </p>
            {/if}
        </div>

        <div class="results-wrap">

            <!-- ── Articles tab ──────────────────────────────────────────── -->
            {#if activeTab === 'articles'}
                {#if articleLoading}
                    <div class="state-center">
                        <span class="loading loading-spinner loading-lg"></span>
                    </div>
                {:else if articleError}
                    <div class="state-error">{articleError}</div>
                {:else if articleResults.length === 0}
                    <p class="state-empty">
                        {$t('search.noArticleResults')} <span class="query-label">"{decodeURIComponent($page.params.query ?? '')}"</span>
                    </p>
                {:else}
                    {#each articleResults as item}
                        <PostCard
                            {item}
                            server=""
                            tags={item.tags || []}
                            userTags={tagList}
                            selectionMode={$selectionMode}
                            selected={$selectedPosts.some((p: any) => p.item_id === item.item_id)}
                            onToggleSelect={handleToggleSelect}
                            onTagClick={(tag) => goto(`/home?tag_id=${tag.tag_id}`)}
                            onTagChange={handleTagChange}
                        />
                    {/each}
                {/if}

            <!-- ── Feeds tab ─────────────────────────────────────────────── -->
            {:else}
                {#if subsLoading}
                    <div class="state-center">
                        <span class="loading loading-spinner loading-lg"></span>
                    </div>
                {:else}
                    {#if matchedSubs.length > 0}
                        <p class="section-label">{$t('search.yourFeeds')}</p>
                        {#each matchedSubs as sub (sub.feed_sha256)}
                            <a class="sub-row" href={`/f/${sub.feed_sha256}`}>
                                {#if sub.icon}
                                    <img class="sub-icon" src={sub.icon} alt="" loading="lazy" />
                                {:else}
                                    <span class="sub-fallback">RSS</span>
                                {/if}
                                <span class="sub-info">
                                    <span class="sub-title">{sub.title}</span>
                                    <span class="sub-url">{sub.url}</span>
                                </span>
                            </a>
                        {/each}
                    {/if}

                    <div class="online-divider">
                        <span class="divider-line"></span>
                        <button class="btn-search-online" onclick={openSearchModal}>
                            {$t('search.searchOnline')}
                        </button>
                        <span class="divider-line"></span>
                    </div>
                {/if}
            {/if}

        </div>

    </div>
</div>
</ScreenShell>

<!-- ── Follow Feed Modal ───────────────────────────────────────────────── -->
{#if modalFeed}
    <FollowFeedModal feed={modalFeed} mode="search" onclose={closeModal} />
{/if}

<style>
    /* ── Centralizer Logic (Idêntico ao HomeTab) ─────────────── */
    .main-content {
        max-width: 42rem;
        margin: 0 auto;
        padding: 0 16px;
    }
    @media (min-width: 768px) {
        .main-content {
            padding: 0;
            margin-left: max(var(--sidebar-w, 240px), calc(50vw - 21rem));
            margin-right: auto;
        }
    }

    /* Search page images follow their own radius/alignment knobs (Auto = theme default). */
    .page-root {
        --cover-image-radius: var(--search-cover-image-radius, var(--ui-radius-sm));
        --cover-image-align: var(--search-cover-image-align, center);
        --cover-image-align-margin: var(--search-cover-image-align-margin, auto);
    }

    /* ── Header & Search ──────────────────────────── */
    .page-header {
        padding: 24px 0 0;
    }

    .search-row {
        display: flex;
        align-items: center;
        gap: 10px;
    }

    .search-form { flex: 1; width: 100%; }
    .search-wrap {
        display: flex;
        align-items: center;
        gap: 12px;
        background: color-mix(in oklch, var(--ui-field-fill) var(--ui-field-fill-opacity, 72%), transparent);
        border: 1px solid var(--ui-border-color);
        border-radius: var(--ui-radius-sm);
        padding: 0 16px;
        height: 46px;
        transition: background 180ms ease, border-color 180ms ease, box-shadow 180ms ease;
    }

    .back-btn {
        display: flex;
        align-items: center;
        justify-content: center;
        flex-shrink: 0;
        width: 46px;
        height: 46px;
        padding: 0;
        background: transparent;
        border: 1px solid var(--ui-border-color);
        border-radius: var(--ui-radius-sm);
        color: var(--color-base-content);
        cursor: pointer;
        transition: border-color var(--ui-dur-1, 150ms) var(--ui-ease, ease),
                    transform var(--ui-dur-1, 150ms) var(--ui-ease, ease),
                    box-shadow var(--ui-dur-1, 150ms) var(--ui-ease, ease);
    }
    .back-btn:hover {
        border-color: color-mix(in oklch, var(--color-base-content) 45%, transparent);
        transform: translateY(-1px);
        box-shadow: var(--ui-shadow-1);
    }
    .back-btn:active { transform: translateY(0); }
    .search-wrap:focus-within {
        background: var(--color-base-100);
        border-color: var(--color-accent);
        box-shadow: 0 0 0 3px color-mix(in oklch, var(--color-accent) 15%, transparent);
    }

    .search-input {
        flex: 1;
        min-width: 0;
        background: transparent; border: none; outline: none;
        font-size: 14px; color: var(--color-base-content); line-height: 1;
        -webkit-appearance: none; appearance: none;
    }
    .search-input::placeholder { color: color-mix(in oklch, var(--color-base-content) 35%, transparent); }
    .search-input::-webkit-search-cancel-button { display: none; }
    .search-input:focus,
    .search-input:focus-visible {
        outline: none !important;
        box-shadow: none !important;
    }

    .search-wrap :global(.search-icon) {
        flex-shrink: 0;
        color: var(--color-accent);
        transition: color 180ms ease;
    }

    /* ── Tab bar (Pill Style) ──────────────────────────────── */
.tab-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 16px 0 12px;
  touch-action: pan-y;
}

    .mode-pill {
        display: flex;
        border: var(--ui-border-width, 1px) solid var(--btn-border-color, var(--ui-border-color));
        border-radius: var(--ui-radius-sm);
        padding: 0;
        gap: 0;
        flex-shrink: 0;
        background: var(--btn-fill, transparent);
        overflow: hidden; /* clips hover/active fill to the pill's own curve */
    }
    .mode-btn {
        display: flex;
        align-items: center;
        gap: 5px;
        padding: 7px 14px;
        border-radius: 0;
        border: none;
        background: transparent;
        font-size: 13px;
        font-weight: 500;
        color: var(--ui-text-muted, color-mix(in oklch, var(--color-base-content) 74%, transparent));
        cursor: pointer;
        transition: background 150ms ease, color 150ms ease, box-shadow 150ms ease;
        white-space: nowrap;
    }
    .mode-btn:hover {
        color: var(--color-base-content);
    }
    .mode-btn.active {
        /* Fills its parcel of the big pill edge-to-edge: no gap ring */
        background: color-mix(in oklch, var(--color-accent) 10%, transparent);
        color: var(--color-accent);
        font-weight: 700;
        /* Relief stays inside, since the outer shadow would be clipped */
        box-shadow: inset 0 1px 0 color-mix(in oklch, white 22%, transparent);
    }

    /* ── Results wrap ─────────────────────────────────────────────────────── */
    .results-wrap {
        border-top: 1px solid var(--color-base-300);
    }

.state-center {
	display: flex;
	flex-direction: column;
	align-items: center;
	gap: 10px;
	padding: 48px 0;
}

.state-empty {
	text-align: center;
	padding: 0 16px;
	color: color-mix(in oklch, var(--color-base-content) 40%, transparent);
	font-size: 15px;
	margin: 0;
}

    .state-error { padding: 16px; color: var(--color-error); text-align: center; }

    .results-meta {
        font-size: 13px;
        color: color-mix(in oklch, var(--color-base-content) 40%, transparent);
        margin: 0 0 0 auto;
        padding: 0;
        min-width: 0;
        overflow: hidden;
        text-overflow: ellipsis;
        white-space: nowrap;
        text-align: right;
    }

    .query-label {
        font-weight: 600;
        color: color-mix(in oklch, var(--color-base-content) 65%, transparent);
    }

    /* ── Followed feed rows ──────────────────────────────────────────────── */
    .section-label {
        font-size: 11px;
        font-weight: 700;
        text-transform: uppercase;
        letter-spacing: 0.06em;
        color: color-mix(in oklch, var(--color-base-content) 40%, transparent);
        padding: 14px 0 4px;
        margin: 0;
    }

    .sub-row {
        display: flex;
        align-items: center;
        gap: 10px;
        padding: 10px 0;
        text-decoration: none;
        border-bottom: 1px solid var(--color-base-300);
        transition: background 0.15s;
    }
    .sub-row:hover {
        background: color-mix(in oklch, var(--color-base-content) 4%, transparent);
        margin: 0 -16px;
        padding-left: 16px;
        padding-right: 16px;
        border-radius: var(--ui-radius-xs);
    }
    .sub-row:active {
        background: color-mix(in oklch, var(--color-base-content) 8%, transparent);
    }

    .sub-icon {
        width: 28px;
        height: 28px;
        border-radius: var(--search-cover-image-radius, var(--ui-radius-xs));
        flex-shrink: 0;
        object-fit: cover;
        background: color-mix(in oklch, var(--color-base-content) 8%, transparent);
    }

    .sub-fallback {
        width: 28px;
        height: 28px;
        border-radius: var(--search-cover-image-radius, var(--ui-radius-xs));
        flex-shrink: 0;
        display: flex;
        align-items: center;
        justify-content: center;
        font-size: 9px;
        font-weight: 800;
        color: color-mix(in oklch, var(--color-base-content) 55%, transparent);
        background: color-mix(in oklch, var(--color-base-content) 8%, transparent);
    }

    .sub-info {
        display: flex;
        flex-direction: column;
        gap: 1px;
        min-width: 0;
    }

    .sub-title {
        font-size: 14px;
        font-weight: 600;
        color: var(--color-base-content);
        overflow: hidden;
        text-overflow: ellipsis;
        white-space: nowrap;
        transition: color 140ms;
    }
    .sub-row:hover .sub-title {
        color: var(--color-accent);
    }

    .sub-url {
        font-size: 11px;
        color: color-mix(in oklch, var(--color-base-content) 50%, transparent);
        overflow: hidden;
        text-overflow: ellipsis;
        white-space: nowrap;
    }

    /* ── Online search divider ───────────────────────────────────────────── */
    .online-divider {
        display: flex;
        align-items: center;
        gap: 12px;
        padding: 18px 0;
    }

    .divider-line {
        flex: 1;
        height: 1px;
        background: var(--color-base-300);
    }

    .btn-search-online {
        font-size: 12px;
        font-weight: 600;
        padding: 6px 14px;
        border-radius: var(--ui-radius-full);
        border: 1px solid var(--color-base-300);
        background: transparent;
        cursor: pointer;
        color: var(--color-base-content);
        white-space: nowrap;
        transition: background 0.15s, border-color 0.15s, color 0.15s;
    }

    .btn-search-online:hover {
        background: color-mix(in oklch, var(--color-accent) 10%, transparent);
        border-color: color-mix(in oklch, var(--color-accent) 60%, transparent);
        color: var(--color-accent);
    }
</style>