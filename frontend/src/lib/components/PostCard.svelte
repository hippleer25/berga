<script lang="ts">
    import { onMount } from 'svelte';
import { untrack } from 'svelte';
import { Heart, ThumbsDown, Bookmark, Check, Tag } from '@lucide/svelte';
import { t, locale } from 'svelte-i18n';
 import { get } from 'svelte/store';
 import { apiFetch } from '$lib/api';
	import { clearFeedCache } from '$lib/stores/feedCache';
	import { showCoverImages, coverImagePosition, embeddedCovers, embeddedCoverPosition, postcardDescLines, showRecommendationScore } from '$lib/stores/preferences';
	import type { TagRef } from '$lib/utils/syncFeedTags';
	import { orderTagsHierarchically } from '$lib/utils/tagTree';
	import { sanitizeInlineHtml } from '$lib/utils/sanitize';

type TagEntry = { tag_id: number; name: string; color?: string; source: string; via?: { tag_id: number; name: string } | null };
type UserTag = { id: number; name: string; color?: string; parent_tag_id?: number | null };

let {
    item,
    server = '',
    selectionMode = false,
    selected = false,
    onToggleSelect,
    tags = [] as TagEntry[],
    onTagClick,
    onTagChange,
    userTags = [] as UserTag[],
    coverVariant = 'feed',
} = $props<{
    item: {
        item_id: string;
        title: string;
        description?: string;
        author?: string;
        link: string;
        pub_date: string;
        feed_title?: string;
        feed_icon?: string;
        feed_sha256?: string;
        liked?: boolean;
        disliked?: boolean;
        saved?: boolean;
        image_url?: string;
        relevance_score?: number;
    };
    server?: string;
    selectionMode?: boolean;
    selected?: boolean;
    onToggleSelect?: (item: any) => void;
    tags?: TagEntry[];
    onTagClick?: (tag: TagEntry) => void;
    /**
     * Notifies the parent of a successful tag assignment so it can mirror the
     * change in its source-of-truth feed array (avoids later re-render wipes
     * of optimistic state, e.g. after bulk-tag rebuilds). The `tag` payload is
     * the canonical entry inserted into `localTags`.
     */
    onTagChange?: (payload: {
        item_id: string;
        tag_id: number;
        action: 'assign' | 'unassign';
        tag?: TagEntry;
    }) => void;
    userTags?: UserTag[];
    /** 'embedded' cards (inside an expanded event cluster) use their own cover knobs. */
    coverVariant?: 'feed' | 'embedded';
}>();

// svelte-ignore state_referenced_locally
let liked = $state(item.liked ?? false);
// svelte-ignore state_referenced_locally
let disliked = $state(item.disliked ?? false);
// svelte-ignore state_referenced_locally
let saved = $state(item.saved ?? false);
$effect(() => {
	item.liked;
	item.disliked;
	item.saved;
	untrack(() => {
		liked = item.liked ?? false;
		disliked = item.disliked ?? false;
		saved = item.saved ?? false;
	});
});
  let likeLoading = $state(false);
  let dislikeLoading = $state(false);
  let saveLoading = $state(false);

  function fmtScore(score?: number): string {
    return (typeof score === 'number' && Number.isFinite(score) ? score : 0).toFixed(2);
  }

    // ── Long press ────────────────────────────────────────────────────────────
    let pressTimer:  ReturnType<typeof setTimeout> | null = null;
    let pressStartX = 0;
    let pressStartY = 0;
    let didLongPress = false;
    let hasToggled   = false;

    function clearTimer() {
        if (pressTimer) { clearTimeout(pressTimer); pressTimer = null; }
    }

    function triggerLongPress() {
        if (hasToggled) return;
        didLongPress = true;
        hasToggled   = true;
        navigator.vibrate?.(40);
        onToggleSelect?.(item);
    }

    // ── Touch (mobile) ────────────────────────────────────────────────────────
    function onTouchStart(e: TouchEvent) {
        pressStartX  = e.touches[0].clientX;
        pressStartY  = e.touches[0].clientY;
        didLongPress = false;
        hasToggled   = false;
        clearTimer();
        pressTimer = setTimeout(triggerLongPress, 400);
    }

    function onTouchMove(e: TouchEvent) {
        const dx = Math.abs(e.touches[0].clientX - pressStartX);
        const dy = Math.abs(e.touches[0].clientY - pressStartY);
        if (dx > 8 || dy > 8) clearTimer();
    }

    function onTouchEnd() { clearTimer(); }

    // ── Mouse long press (desktop, left button) ───────────────────────────────
    function onMouseDown(e: MouseEvent) {
        if (e.button !== 0) return;
        pressStartX  = e.clientX;
        pressStartY  = e.clientY;
        didLongPress = false;
        hasToggled   = false;
        clearTimer();
        pressTimer = setTimeout(triggerLongPress, 500);
    }

    function onMouseMove(e: MouseEvent) {
        const dx = Math.abs(e.clientX - pressStartX);
        const dy = Math.abs(e.clientY - pressStartY);
        if (dx > 6 || dy > 6) clearTimer();
    }

    function onMouseUp()    { clearTimer(); }
    function onMouseLeave() { clearTimer(); }

    // ── Right-click → selection (desktop) ────────────────────────────────────
    function onContextMenu(e: MouseEvent) {
        e.preventDefault();
        clearTimer();
        if (hasToggled) return;
        hasToggled = true;
        onToggleSelect?.(item);
    }

    // ── Card click ────────────────────────────────────────────────────────────
    function handleCardClick(e: MouseEvent) {
        if (didLongPress) {
            didLongPress = false;
            e.preventDefault();
            return;
        }
        if (selectionMode) {
            e.preventDefault();
            onToggleSelect?.(item);
        }
    }

    // ── Checkbox circle ───────────────────────────────────────────────────────
    function handleCheckboxClick(e: MouseEvent) {
        e.preventDefault();
        e.stopPropagation();
        onToggleSelect?.(item);
    }

    // ── Voting (optimistic) ────────────────────────────────────────────────
    async function sendVote(type: 'like' | 'dislike') {
        if (!item.item_id) return;
        if (type === 'like'    && likeLoading)    return;
        if (type === 'dislike' && dislikeLoading) return;

        if (type === 'like')    likeLoading    = true;
        else                    dislikeLoading = true;

        const prevLiked = liked;
        const prevDisliked = disliked;

        // Optimistic: paint the button now, revert only on failure.
        if (type === 'like') {
            liked = !liked;
            if (liked) disliked = false;
        } else {
            disliked = !disliked;
            if (disliked) liked = false;
        }

        try {
            const res = await apiFetch(`/api/feed/${item.item_id}/${type}`, {
                method:      'POST',
                credentials: 'include',
                headers:     { 'Content-Type': 'application/json' },
            });

            if (res.status === 401) { window.location.replace('/'); return; }
            if (!res.ok) throw new Error(`Error ${res.status}`);
        } catch (err) {
            console.error(`Vote ${type} failed:`, err);
            liked = prevLiked;
            disliked = prevDisliked;
        } finally {
            if (type === 'like')    likeLoading    = false;
            else                    dislikeLoading = false;
        }
    }

    function handleLike(e: MouseEvent) {
        e.preventDefault();
        e.stopPropagation();
        sendVote('like');
    }
  function handleDislike(e: MouseEvent) {
    e.preventDefault();
    e.stopPropagation();
    sendVote('dislike');
  }

// ── Save ────────────────────────────────────────────────────────────────
async function toggleSave(e: MouseEvent) {
    e.preventDefault();
    e.stopPropagation();
    if (saveLoading || !item.item_id) return;
    saveLoading = true;
    try {
        const res = await apiFetch(`/api/feed/${item.item_id}/save`, {
            method: saved ? 'DELETE' : 'POST',
            credentials: 'include',
        });
        if (!res.ok) throw new Error(`Error ${res.status}`);
        saved = !saved;
    } catch (err) {
        console.error('Save failed:', err);
    } finally {
        saveLoading = false;
    }
}

// ── Tag assignment ──────────────────────────────────────────────────────
// svelte-ignore state_referenced_locally
let localTags = $state<TagEntry[]>(tags);
$effect(() => {
	tags;
	untrack(() => { localTags = tags; });
});
let tagDropdownOpen = $state(false);
// Hierarchy-aware ordering for the tag picker (parent tags before children).
const orderedUserTags = $derived(orderTagsHierarchically(userTags));
let tagAssignLoading = $state(false);

function toggleTagDropdown(e: MouseEvent) {
    e.preventDefault();
    e.stopPropagation();
    tagDropdownOpen = !tagDropdownOpen;
}

async function assignTag(tagId: number, e: MouseEvent) {
    e.preventDefault();
    e.stopPropagation();
    if (!item.item_id || tagAssignLoading) return;
    tagAssignLoading = true;
    try {
        const res = await apiFetch('/api/tags/assign', {
            method: 'POST',
            credentials: 'include',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ item_id: item.item_id, tag_id: tagId }),
        });
        if (res.ok) {
            clearFeedCache();
            const ut = (userTags as UserTag[]).find(u => u.id === tagId);
            const entry = {
                tag_id: tagId,
                name: ut?.name ?? '',
                color: ut?.color,
                source: 'manual' as const
            };
            const existing = localTags.find(lt => lt.tag_id === tagId);
            if (existing && existing.source === 'manual') {
                // Already manually tagged — nothing to change.
            } else if (existing) {
                // Upgrade inherited/auto entries in place (the server replaces
                // the inherited row with the direct manual one).
                localTags = localTags.map(lt => (lt.tag_id === tagId ? entry : lt));
                onTagChange?.({ item_id: item.item_id, tag_id: tagId, action: 'assign', tag: entry });
            } else {
                localTags = [...localTags, entry];
                onTagChange?.({ item_id: item.item_id, tag_id: tagId, action: 'assign', tag: entry });
            }
        }
    } catch { /* */ }
    finally { tagAssignLoading = false; }
}

async function unassignTag(tagId: number, e: MouseEvent) {
    e.preventDefault();
    e.stopPropagation();
    if (!item.item_id || tagAssignLoading) return;
    // Only manual tags can be removed via the UI (the DELETE endpoint only
    // touches source='manual' rows; auto tags would reappear on next refresh).
    const tag = localTags.find(lt => lt.tag_id === tagId);
    if (!tag || (tag.source && tag.source !== 'manual')) return;
    tagAssignLoading = true;
    try {
        const res = await apiFetch('/api/tags/assign', {
            method: 'DELETE',
            credentials: 'include',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ item_id: item.item_id, tag_id: tagId }),
        });
        if (res.ok) {
            clearFeedCache();
            localTags = localTags.filter(lt => lt.tag_id !== tagId);
            onTagChange?.({ item_id: item.item_id, tag_id: tagId, action: 'unassign' });
        }
    } catch { /* */ }
    finally { tagAssignLoading = false; }
}

function handleTagOutsideClick(e: MouseEvent) {
    if (tagDropdownOpen && !(e.target as HTMLElement).closest('.tag-assign-wrap')) {
        tagDropdownOpen = false;
    }
}

onMount(() => {
    document.addEventListener('click', handleTagOutsideClick);
    return () => document.removeEventListener('click', handleTagOutsideClick);
});

    // ── Helpers ───────────────────────────────────────────────────────────────
	function formatDate(dateStr: string): string {
        const now  = new Date();
        const date = new Date(dateStr);
        const ms   = now.getTime() - date.getTime();
        const min  = Math.floor(ms / 60_000);
        const h    = Math.floor(ms / 3_600_000);
        const d    = Math.floor(ms / 86_400_000);

        if (min < 1)  return get(t)('postcard.now');
        if (min < 60) return `${min}${get(t)('postcard.minutesShort')}`;
        if (h   < 24) return `${h}${get(t)('postcard.hoursShort')}`;
        if (d   < 7)  return `${d}${get(t)('postcard.daysShort')}`;

        return date.toLocaleDateString(get(locale) ?? 'en', {
            day:   '2-digit',
            month: 'short',
            year:  date.getFullYear() !== now.getFullYear() ? 'numeric' : undefined,
	});
	}

	let formattedDate = $derived.by(() => formatDate(item.pub_date));

	function getDomain(url: string) {
        try { return new URL(url).hostname.replace('www.', ''); }
        catch { return url; }
    }

    function hideImage(event: Event) {
        (event.currentTarget as HTMLImageElement).style.display = 'none';
    }

	// ── Cover image helpers ─────────────────────────────────────────────────
	let showCover = $derived.by(() => {
		if (!item.image_url) return false;
		if (coverVariant === 'embedded') {
			const mode = $embeddedCovers;
			return mode === 'on' || (mode === 'auto' && $showCoverImages);
		}
		return $showCoverImages;
	});
	let coverPos = $derived(coverVariant === 'embedded' ? $embeddedCoverPosition : $coverImagePosition);

	function onCoverError(event: Event) {
		(event.currentTarget as HTMLElement).style.display = 'none';
	}
</script>


<!-- svelte-ignore a11y_no_noninteractive_element_interactions, a11y_click_events_have_key_events -->
<article
    class="post-card"
    class:is-selected={selected}
    class:sel-mode={selectionMode}
    class:cover-right={showCover && coverPos === 'right'}
    class:cover-bottom={showCover && coverPos === 'bottom'}
    ontouchstart={onTouchStart}
    ontouchmove={onTouchMove}
    ontouchend={onTouchEnd}
    onmousedown={onMouseDown}
    onmousemove={onMouseMove}
    onmouseup={onMouseUp}
    onmouseleave={onMouseLeave}
    oncontextmenu={onContextMenu}
    onclick={handleCardClick}
>
    <!-- ── Seleção: círculo ABSOLUTO sobre o ícone do feed ─────────────── -->
    <div class="post-content">

    <!-- Publisher row -->
    <header class="publisher-row">
      {#if selectionMode}
        <button
            class="sel-circle"
            onclick={handleCheckboxClick}
            aria-label={selected ? $t('postcard.deselect') : $t('postcard.select')}
            aria-checked={selected}
            role="checkbox"
            tabindex={0}
        >
            {#if selected}
                <Check size={11} strokeWidth={3.5} />
            {/if}
        </button>
      {/if}
      <a
        href={item.feed_sha256 ? `/f/${item.feed_sha256}` : undefined}
        class="feed-link"
        onclick={(e) => { if (selectionMode) { e.preventDefault(); e.stopPropagation(); } }}
      >
        {#if item.feed_icon}
          <img
            src={item.feed_icon}
            alt={item.feed_title ?? ''}
            class="feed-icon"
            onerror={hideImage}
          />
        {/if}
        <span class="feed-title">{item.feed_title ?? getDomain(item.link)}</span>
      </a>
      {#if item.author}
        <span class="separator" aria-hidden="true">·</span>
        <span class="author">{item.author}</span>
      {/if}
      <time class="pub-date" datetime={item.pub_date}>{formattedDate}</time>
    </header>

        <!-- Title -->
        <a
            href="/a/{item.item_id}"
            class="title-link"
            tabindex={selectionMode ? -1 : 0}
            onclick={(e) => { if (selectionMode) { e.preventDefault(); e.stopPropagation(); } }}
        >
            {item.title}
        </a>

		<!-- Description -->
		{#if item.description && $postcardDescLines > 0}
			<p class="description" style="--desc-lines: {$postcardDescLines};">
				{@html sanitizeInlineHtml(item.description)}
			</p>
		{/if}

		{#if showCover && coverPos === 'bottom'}
			<img
				src={item.image_url}
				alt=""
				class="cover-image cover-image--bottom"
				onerror={onCoverError}
			/>
		{/if}

<!-- Tag chips -->
{#if localTags.length > 0}
<div class="tag-chips">
{#each localTags as tag (tag.tag_id)}
<button
class="tag-chip"
class:tag-chip--auto={tag.source && tag.source !== 'manual' && tag.source !== 'inherited'}
class:tag-chip--inherited={tag.source === 'inherited'}
style="--chip-color: {tag.color || '#3b82f6'}"
onclick={() => onTagClick?.(tag)}
disabled={!onTagClick}
title={tag.source === 'inherited'
  ? `${$t('tags.viaTag', { values: { name: tag.via?.name ?? '' } })}`
  : tag.source && tag.source !== 'manual' ? $t('postcard.autoTagTooltip') : undefined}
>
{tag.name}
</button>
{/each}
</div>
{/if}

		<!-- Actions -->
    {#if !selectionMode}
      <footer class="actions-row">
        <button
          onclick={handleLike}
          class="action-btn"
          class:action-active={liked}
          aria-label={liked ? $t('postcard.unlike') : $t('postcard.like')}
          aria-pressed={liked}
        >
          <Heart size={15} fill={liked ? 'currentColor' : 'none'} />
        </button>

<button
    onclick={handleDislike}
    class="action-btn"
    class:action-active={disliked}
    aria-label={disliked ? $t('postcard.undoDislike') : $t('postcard.dislike')}
    aria-pressed={disliked}
    >
    <ThumbsDown size={15} fill={disliked ? 'currentColor' : 'none'} />
    </button>

        {#if $showRecommendationScore}
          <span
            class="score-pill score-pill-{(item.relevance_score ?? 0) >= 0.6 ? 'high' : (item.relevance_score ?? 0) >= 0.3 ? 'mid' : 'low'}"
            title="Recommendation score"
          >{fmtScore(item.relevance_score)}</span>
        {/if}

	<!-- svelte-ignore a11y_no_static_element_interactions, a11y_click_events_have_key_events -->
	<div class="tag-assign-wrap" onclick={(e) => e.stopPropagation()}>
		<button
			onclick={toggleTagDropdown}
			disabled={tagAssignLoading}
			class="action-btn"
			class:action-tag-active={localTags.length > 0}
			aria-label={$t('postcard.tag')}
			aria-expanded={tagDropdownOpen}
		>
			{#if tagAssignLoading}
				<span class="loading loading-spinner loading-xs"></span>
			{:else}
				<Tag size={15} />
			{/if}
		</button>
		{#if tagDropdownOpen}
			<!-- svelte-ignore a11y_no_static_element_interactions, a11y_click_events_have_key_events -->
			<div class="tag-dropdown" onclick={(e) => e.stopPropagation()}>
{#if userTags.length === 0}
				<p class="tag-dropdown-empty">{$t('postcard.noTagsYet')}</p>
			{:else}
				{#each orderedUserTags as node (node.tag.id)}
					{@const ut = node.tag}
					{@const assigned = localTags.find((t: TagRef) => t.tag_id === ut.id)}
					{@const isAssigned = !!assigned}
					{@const isAuto = isAssigned && !!assigned!.source && assigned!.source !== 'manual' && assigned!.source !== 'inherited'}
					{@const isManual = isAssigned && assigned!.source === 'manual'}
					<button
						class="tag-dropdown-item"
						class:tag-dropdown-item--assigned={isAssigned}
						class:tag-dropdown-item--auto={isAuto}
						style="padding-left: {10 + node.depth * 14}px"
						onclick={(e) => isManual ? unassignTag(ut.id, e) : assignTag(ut.id, e)}
						disabled={tagAssignLoading || isAuto}
						title={isAuto ? $t('postcard.autoTagTooltip') : undefined}
					>
						<span class="tag-dot" style="background: {ut.color || '#3b82f6'}"></span>
						<span class="tag-dropdown-item-text" class:tag-dropdown-item-text--child={node.depth > 0}>{ut.name}</span>
						{#if isAuto}
							<span class="tag-auto-badge" title={$t('postcard.autoTagTooltip')}>{$t('postcard.autoTag')}</span>
						{:else if isAssigned}
							<Check size={12} class="tag-check" />
						{/if}
					</button>
				{/each}
			{/if}
			</div>
		{/if}
	</div>

	<button
		onclick={toggleSave}
		disabled={saveLoading}
		class="action-btn action-save"
		class:action-save-active={saved}
		aria-label={saved ? $t('postcard.unsave') : $t('postcard.save')}
		aria-pressed={saved}
	>
		{#if saveLoading}
			<span class="loading loading-spinner loading-xs"></span>
		{:else}
			<Bookmark size={15} fill={saved ? 'currentColor' : 'none'} />
		{/if}
	</button>
	</footer>
    {/if}
    </div>

	<!-- Cover image right -->
	{#if showCover && coverPos === 'right'}
		<img
			src={item.image_url}
			alt=""
			class="cover-image cover-image--right"
			onerror={onCoverError}
		/>
	{/if}
</article>


<style>
    /* ── Card ────────────────────────────────────────────────── */
    .post-card {
        position: relative;
        display: flex;
        align-items: flex-start;
        padding: var(--postcard-pad-top, 12px) var(--postcard-pad-x, 6px) var(--postcard-pad-bottom, 4px);
        border-bottom: 1px solid var(--color-base-300); /* Cleaner than color-mix */
        transition: background 120ms ease, padding 180ms ease, border-radius 120ms ease;
        -webkit-tap-highlight-color: transparent;
        user-select: none;
        cursor: default;
    }
.post-card:hover {
  background: var(--color-base-200);
  border-radius: var(--ui-hover-radius, var(--ui-radius-lg));
}
.post-card:active:not(.sel-mode) {
  background: color-mix(in oklch, var(--color-base-content) 8%, transparent);
  border-radius: var(--ui-hover-radius, var(--ui-radius-lg));
}
    .post-card.is-selected {
        background: color-mix(in oklch, var(--color-accent) 8%, transparent);
        border-radius: var(--ui-hover-radius, var(--ui-radius-lg));
        /* Extra padding pushes the content away from the ring so it never
           touches the text (embedded cards have zero horizontal padding). */
        padding: calc(var(--postcard-pad-top, 12px) + 3px)
                 calc(var(--postcard-pad-x, 6px) + 6px)
                 calc(var(--postcard-pad-bottom, 4px) + 5px);
        outline: 2px solid var(--color-accent);
        outline-offset: -2px; /* ring hugs the row from the inside */
    }
    .post-card.sel-mode {
        cursor: pointer;
    }

    /* ── Selection overlay: circle sits on top of the feed icon ─── */
    .sel-circle {
        position: absolute;
        top: -4px;
        left: -4px;
        z-index: 5;
        flex-shrink: 0;
        width: 22px;
        height: 22px;
        border-radius: 50%;
        border: 2px solid var(--ui-border-strong, color-mix(in oklch, var(--color-base-content) 38%, transparent));
        background: var(--color-base-100);
        display: flex;
        align-items: center;
        justify-content: center;
        cursor: pointer;
        color: transparent;
        transition: background 150ms, border-color 150ms, color 150ms, box-shadow 150ms;
        padding: 0;
        box-shadow: 0 1px 4px color-mix(in oklch, black 18%, transparent);
    }
    .is-selected .sel-circle {
        background: var(--color-accent);
        border-color: var(--color-accent);
        color: var(--color-base-100); /* Dark icon on yellow button */
        box-shadow: 0 1px 6px color-mix(in oklch, var(--color-accent) 40%, transparent);
    }

    /* ── Body ────────────────────────────────────────────────── */
    .post-content {
        flex: 1;
        min-width: 0;
    }

	/* ── Cover images ────────────────────────────────────────── */
	.cover-image {
		border-radius: var(--cover-image-radius, var(--ui-radius-sm));
		object-position: var(--cover-image-align, center) center;
		flex-shrink: 0;
	}
	:global([data-cover-fit='fill']) .cover-image {
		object-fit: cover;
	}
	:global([data-cover-fit='proportions']) .cover-image {
		object-fit: contain;
	}
	.cover-image--right {
		width: min(var(--cover-max-w, 110px), 45vw);
		height: var(--cover-max-h, 80px);
		margin-left: 10px;
		margin-top: 2px;
	}
	.cover-image--bottom {
		width: 100%;
		max-height: var(--cover-max-h, 160px);
		margin-bottom: 8px;
	}
	/* Proportions mode: let the box hug the photo (instead of letterboxing
	   inside the dedicated area) so the corner radius clips the photo itself. */
	:global([data-cover-fit='proportions']) .cover-image--right {
		width: auto;
		height: auto;
		max-width: min(var(--cover-max-w, 110px), 45vw);
		max-height: var(--cover-max-h, 80px);
	}
	:global([data-cover-fit='proportions']) .cover-image--bottom {
		width: auto;
		height: auto;
		max-width: 100%;
		max-height: var(--cover-max-h, 160px);
		margin-inline: var(--cover-image-align-margin, auto);
	}

    /* ── Publisher row ───────────────────────────────────────── */
    .publisher-row {
        position: relative;
        display: flex;
        align-items: center;
        gap: 5px;
        margin-bottom: 6px;
        min-width: 0;
    }

.feed-icon {
  width: 15px;
  height: 15px;
  border-radius: 50%;
  object-fit: contain;
  flex-shrink: 0;
}

.feed-link {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  min-width: 0;
  flex: 0 1 auto;
  text-decoration: none;
  color: inherit;
}

.feed-title {
  font-size: 11.5px;
  font-weight: 700;
  color: var(--color-accent);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  flex: 0 1 auto;
  min-width: 0;
}

    .separator {
        font-size: 11px;
        color: var(--ui-text-faint, color-mix(in oklch, var(--color-base-content) 48%, transparent));
        flex-shrink: 0;
    }

    .author {
        font-size: 11.5px;
        color: var(--ui-text-subtle, color-mix(in oklch, var(--color-base-content) 62%, transparent));
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
        flex: 0 1 auto; /* Pode encolher, mas não crescer além do necessário */
        min-width: 0;
    }

    .pub-date {
        margin-left: auto;
        font-size: 11px;
        color: var(--ui-text-subtle, color-mix(in oklch, var(--color-base-content) 62%, transparent));
        white-space: nowrap;
        flex-shrink: 0;
        padding-left: 8px;
    }

    /* ── Title ───────────────────────────────────────────────── */
.title-link {
display: block;
font-family: var(--font-post-title);
        font-size: calc(16px * var(--postcard-title-scale, 1));
        font-weight: var(--postcard-title-weight, 500);
        line-height: 1.4;
        margin-bottom: 6px;
        color: var(--color-base-content);
        text-decoration: none;
        transition: color 140ms;
        display: -webkit-box;
        -webkit-line-clamp: 3;
        line-clamp: 3;
        -webkit-box-orient: vertical;
        overflow: hidden;
    }
.title-link:hover {
  color: var(--color-accent);
}
.title-link:active {
  opacity: 0.7;
}

	/* ── Description ─────────────────────────────────────────── */
	.description {
		font-family: var(--font-article-body);
		font-size: calc(13.5px * var(--postcard-desc-scale, 1));
		font-weight: 400; /* Regular weight is better for long body text */
		line-height: 1.5;
		letter-spacing: var(--article-letter-spacing, normal);
		color: var(--ui-text-muted, color-mix(in oklch, var(--color-base-content) 74%, transparent));
		margin-bottom: 8px;
		display: -webkit-box;
		-webkit-line-clamp: var(--desc-lines, 2);
		line-clamp: var(--desc-lines, 2);
		-webkit-box-orient: vertical;
		overflow: hidden;
	}

	/* ── Tag chips ──────────────────────────────────────────── */
	.tag-chips {
		display: flex;
		flex-wrap: wrap;
		gap: 4px;
		margin-bottom: 6px;
	}
.tag-chip {
	font-size: 10px;
	font-weight: 600;
	letter-spacing: 0.02em;
	padding: 2px 7px;
	border-radius: var(--ui-radius-chip, var(--ui-radius-full));
	border: none;
	background: color-mix(in oklch, var(--chip-color) 14%, transparent);
	color: var(--chip-color);
	white-space: nowrap;
	line-height: 1.5;
	cursor: default;
}
.tag-chip:not(:disabled) {
	cursor: pointer;
	transition: background 100ms;
}
.tag-chip:not(:disabled):hover {
	background: color-mix(in oklch, var(--chip-color) 24%, transparent);
}
.tag-chip--auto {
	border: 1px dashed color-mix(in oklch, var(--chip-color) 50%, transparent);
	opacity: 0.85;
}
/* Inherited (via a child tag): dotted border, one step quieter than auto. */
.tag-chip--inherited {
	border: 1px dotted color-mix(in oklch, var(--chip-color) 45%, transparent);
	opacity: 0.75;
	font-weight: 500;
}

    /* ── Actions ─────────────────────────────────────────────── */
    .actions-row {
        display: flex;
        align-items: center;
        gap: 2px;
        padding-bottom: 4px;
    }

    .action-btn {
        display: flex;
        align-items: center;
        justify-content: center;
        width: 30px;
        height: 30px;
        border-radius: var(--ui-radius-xs); /* Less rounded, more robust */
        border: none;
        background: transparent;
        color: var(--ui-text-muted, color-mix(in oklch, var(--color-base-content) 74%, transparent));
        cursor: pointer;
        transition: background 120ms, color 120ms;
    }
.action-btn:hover {
  background: color-mix(in oklch, var(--color-base-content) 8%, transparent);
  color: var(--color-base-content);
}
.action-btn:active {
  transform: scale(0.88);
}
    .action-btn:disabled { opacity: 0.5; cursor: default; }

    /* ── Recommendation score pill (debug) ─────────────────── */
    .score-pill {
        flex-shrink: 0;
        margin-left: 4px;
        padding: 1px 6px;
        border-radius: var(--ui-radius-full);
        font-size: 10px;
        font-family: ui-monospace, monospace;
        line-height: 1.6;
        user-select: none;
        cursor: default;
        background: color-mix(in oklch, var(--color-base-content) 10%, transparent);
        color: var(--ui-text-subtle, color-mix(in oklch, var(--color-base-content) 62%, transparent));
    }
    .score-pill-mid {
        color: var(--color-accent);
        background: color-mix(in oklch, var(--color-accent) 14%, transparent);
    }
    .score-pill-high {
        color: var(--color-success, var(--color-accent));
        background: color-mix(in oklch, var(--color-success, var(--color-accent)) 16%, transparent);
    }
    .score-pill-low { opacity: 0.7; }

/* Like/Dislike colors aligned with the theme without being too loud */
.action-active {
	color: var(--color-error) !important;
	animation: vote-pop 200ms ease;
}
@keyframes vote-pop {
	0% { transform: scale(1); }
	50% { transform: scale(1.25); }
	100% { transform: scale(1); }
}

.action-save-active {
    color: var(--color-accent) !important;
}
.action-tag-active {
    color: var(--color-accent) !important;
}

.tag-assign-wrap { position: relative; display: inline-flex; margin-left: auto; }
.tag-dropdown {
    position: absolute;
    bottom: calc(100% + 6px);
    right: 0;
    left: auto;
    transform: none;
    z-index: 50;
    background: var(--color-base-100);
    border: 1px solid var(--color-base-300);
    border-radius: var(--ui-radius-sm);
    box-shadow: 0 8px 24px color-mix(in oklch, black 20%, transparent);
    padding: 4px;
    min-width: 200px;
    max-width: min(260px, calc(100vw - 24px));
    max-height: 280px;
    overflow-x: hidden;
    overflow-y: auto;
    scrollbar-width: thin;
    animation: tag-drop-pop 150ms cubic-bezier(0.22, 1, 0.36, 1) both;
}
@keyframes tag-drop-pop {
    from { opacity: 0; transform: translateY(4px) scale(0.97); }
    to { opacity: 1; transform: translateY(0) scale(1); }
}
.tag-dropdown-empty {
    padding: 12px;
    font-size: 12px;
    color: color-mix(in oklch, var(--color-base-content) 50%, transparent);
    text-align: center;
    margin: 0;
}
.tag-dropdown-item {
    display: flex;
    align-items: center;
    gap: 8px;
    width: 100%;
    padding: 9px 12px;
    border: none;
    background: transparent;
    cursor: pointer;
    font-size: 13px;
    font-weight: 500;
    color: var(--color-base-content);
    border-radius: var(--ui-radius-xs);
    transition: background 110ms;
    text-align: left;
}
.tag-dropdown-item:hover { background: var(--color-base-200); }
.tag-dropdown-item--assigned { color: var(--color-accent); }
.tag-dropdown-item--auto { opacity: 0.7; cursor: not-allowed; }
.tag-dropdown-item--auto:hover { background: transparent; }
.tag-dropdown-item-text { flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.tag-dropdown-item-text--child { font-weight: 400; opacity: 0.9; }
.tag-dot { width: 10px; height: 10px; border-radius: 50%; flex-shrink: 0; }
.tag-dropdown-item :global(.tag-check) { flex-shrink: 0; color: var(--color-accent); }
.tag-auto-badge {
	flex-shrink: 0;
	font-size: 9px;
	font-weight: 700;
	text-transform: uppercase;
	letter-spacing: 0.04em;
	padding: 1px 5px;
	border-radius: var(--ui-radius-xs);
	background: color-mix(in oklch, var(--color-base-content) 10%, transparent);
	color: color-mix(in oklch, var(--color-base-content) 55%, transparent);
}
</style>
