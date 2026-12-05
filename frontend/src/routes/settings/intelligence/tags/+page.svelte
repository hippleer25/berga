<script lang="ts">
  import { onMount, tick } from 'svelte';
  import Tag from '@lucide/svelte/icons/tag';
  import Plus from '@lucide/svelte/icons/plus';
  import RefreshCw from '@lucide/svelte/icons/refresh-cw';
  import Trash2 from '@lucide/svelte/icons/trash-2';
  import ChevronDown from '@lucide/svelte/icons/chevron-down';
  import ChevronRight from '@lucide/svelte/icons/chevron-right';
  import X from '@lucide/svelte/icons/x';
  import Search from '@lucide/svelte/icons/search';
  import CornerDownRight from '@lucide/svelte/icons/corner-down-right';
  import { t } from 'svelte-i18n';
  import { get } from 'svelte/store';
  import { ripple } from '$lib/actions/ripple';
  import { apiFetch } from '$lib/api';

  interface FeedInfo { feed_sha256: string; feed_title: string; }
  interface FolderInfo { id: string; name: string; }

  interface SmartTag {
    id: number;
    name: string;
    color: string | null;
    parent_tag_id: number | null;
    parent_name?: string | null;
    feed_scope: string[] | string | null;
    folder_scope: string[] | string | null;
    regex_pattern: string | null;
    regex_flags: string | null;
    ai_include_terms: string[] | string | null;
    ai_exclude_terms: string[] | string | null;
    ai_threshold: number;
    ai_negate_threshold: number | null;
    ai_reinforcement_enabled: boolean | number;
    enabled_layers: string | null;
    centroid_manual_count: number;
    ai_ready?: boolean | null;
    article_count?: number;
    created_at: string;
    updated_at: string;
  }

  let tags = $state<SmartTag[]>([]);
  let feeds = $state<FeedInfo[]>([]);
  let folders = $state<FolderInfo[]>([]);
  let loading = $state(true);
  let evaluating = $state(false);

  // Draft copy of the expanded tag with coercion applied (boolean flags).
  type TagDraft = Omit<SmartTag, 'ai_reinforcement_enabled'> & { ai_reinforcement_enabled: boolean };

  // Inline expansion: one open tag at a time, edited in place (no modal).
  let expandedId = $state<number | null>(null);
  let draft = $state<TagDraft | null>(null);
  let aiIncludeText = $state('');
  let aiExcludeText = $state('');
  let regexError = $state('');
  let busyFields = $state<Record<string, boolean>>({});
  let fieldErrors = $state<Record<string, string>>({});
  let deleteConfirmId = $state<number | null>(null);
  let scopeSearch = $state({ feed: '', folder: '' });
  let nameInputEl: HTMLInputElement | null = null;

  onMount(() => {
    loadTags();
    loadStructure();
  });

  async function loadTags() {
    loading = true;
    try {
      const res = await apiFetch('/api/tags', { credentials: 'include' });
      if (!res.ok) throw new Error(`Error ${res.status}`);
      const data = await res.json();
      tags = data.tags || [];
    } catch (err) {
      console.error('Failed to load tags:', err);
    } finally {
      loading = false;
    }
  }

  async function loadStructure() {
    try {
      const res = await apiFetch('/api/list-subscriptions', { credentials: 'include' });
      if (!res.ok) return;
      const raw = await res.json();
      const items: any[] = Array.isArray(raw) ? raw : (raw.feeds ?? []);
      const feedList: FeedInfo[] = [];
      const folderMap = new Map<string, FolderInfo>();
      for (const f of items) {
        if (f._empty_folder) {
          if (f.folder && f.folder.id != null && !folderMap.has(String(f.folder.id))) {
            folderMap.set(String(f.folder.id), { id: String(f.folder.id), name: f.folder.name || `Folder ${f.folder.id}` });
          }
          continue;
        }
        if (f.feed_sha256) {
          feedList.push({ feed_sha256: f.feed_sha256, feed_title: f.title || f.url || f.feed_sha256 });
        }
        if (f.folder && f.folder.id != null && !folderMap.has(String(f.folder.id))) {
          folderMap.set(String(f.folder.id), { id: String(f.folder.id), name: f.folder.name || `Folder ${f.folder.id}` });
        }
      }
      const seen = new Set<string>();
      feeds = feedList.filter(f => { if (seen.has(f.feed_sha256)) return false; seen.add(f.feed_sha256); return true; });
      folders = [...folderMap.values()];
    } catch (err) {
      console.error('Failed to load structure:', err);
    }
  }

  function toArray(val: any): string[] {
    if (Array.isArray(val)) return val;
    if (typeof val === 'string') {
      try { const p = JSON.parse(val); return Array.isArray(p) ? p : []; } catch { return val.split(',').map((s: string) => s.trim()).filter(Boolean); }
    }
    return [];
  }

  function toDraft(t: SmartTag): TagDraft {
    return {
      ...t,
      feed_scope: [...toArray(t.feed_scope)],
      folder_scope: [...toArray(t.folder_scope)],
      ai_include_terms: [...toArray(t.ai_include_terms)],
      ai_exclude_terms: [...toArray(t.ai_exclude_terms)],
      ai_reinforcement_enabled: t.ai_reinforcement_enabled === true || t.ai_reinforcement_enabled === 1,
    };
  }

  // ── Tree ordering (rows + parent picker) ──────────────────────────────────
  interface TagNode { tag: SmartTag; depth: number; }

  function buildTagTree(): TagNode[] {
    const childrenOf = new Map<number | null, SmartTag[]>();
    for (const t of tags) {
      const key = t.parent_tag_id ?? null;
      const list = childrenOf.get(key) || [];
      list.push(t);
      childrenOf.set(key, list);
    }
    for (const list of childrenOf.values()) list.sort((a, b) => a.name.localeCompare(b.name));
    const out: TagNode[] = [];
    const visit = (parent: number | null, depth: number) => {
      for (const t of childrenOf.get(parent) || []) {
        out.push({ tag: t, depth });
        visit(t.id, depth + 1);
      }
    };
    visit(null, 0);
    const visited = new Set(out.map(n => n.tag.id));
    for (const t of tags) if (!visited.has(t.id)) out.push({ tag: t, depth: 0 });
    return out;
  }

  function ancestorsOfInList(tagId: number | null): number[] {
    const chain: number[] = [];
    const seen = new Set<number>();
    let cur = tagId;
    while (cur != null && !seen.has(cur)) {
      seen.add(cur);
      const t = tags.find(x => x.id === cur);
      const parent = t?.parent_tag_id ?? null;
      if (parent != null) chain.push(parent);
      cur = parent;
    }
    return chain;
  }

  function descendantsOfInList(tagId: number): Set<number> {
    const childrenOf = new Map<number, number[]>();
    for (const t of tags) {
      if (t.parent_tag_id != null) childrenOf.set(t.parent_tag_id, [...(childrenOf.get(t.parent_tag_id) || []), t.id]);
    }
    const out = new Set<number>();
    const stack = [...(childrenOf.get(tagId) || [])];
    while (stack.length) {
      const tid = stack.pop()!;
      if (out.has(tid)) continue;
      out.add(tid);
      stack.push(...(childrenOf.get(tid) || []));
    }
    return out;
  }

  function parentDisabled(pt: SmartTag): boolean {
    if (!draft) return false;
    if (pt.id === draft.id) return true;
    return descendantsOfInList(draft.id).has(pt.id);
  }

  function childEligible(t: SmartTag): boolean {
    if (!draft) return false;
    if (t.id === draft.id) return false;
    if (descendantsOfInList(draft.id).has(t.id)) return false;
    if (ancestorsOfInList(draft.id).includes(t.id)) return false;
    return true;
  }

  function childrenOf(tagId: number): SmartTag[] {
    return tags.filter(t => t.parent_tag_id === tagId).sort((a, b) => a.name.localeCompare(b.name));
  }

  // ── Display helpers ───────────────────────────────────────────────────────
  function displayName(tag: SmartTag): string {
    return tag.name?.trim() || get(t)('tags.unnamed');
  }

  function layerBadges(tag: SmartTag): { key: string; icon: string; inactive: boolean }[] {
    const layers = (tag.enabled_layers || '').split(',').filter(Boolean);
    const keys = layers.filter(l => l !== 'manual');
    const icons: Record<string, string> = { feed: 'F', folder: 'D', regex: 'R', ai: 'A' };
    return keys.map(k => ({ key: k, icon: icons[k] || k, inactive: k === 'ai' && tag.ai_ready === false }));
  }

  function hasLayer(key: string): boolean {
    if (!draft) return false;
    return (draft.enabled_layers || '').split(',').includes(key);
  }

  function activeLayers(tag: SmartTag): string[] {
    return (tag.enabled_layers || '').split(',').filter(l => l && l !== 'manual');
  }

  // ── Create / expand / save ────────────────────────────────────────────────
  async function createTag() {
    try {
      const res = await apiFetch('/api/tags', {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: '', color: '#3b82f6' }),
      });
      const data = await res.json();
      if (!res.ok) return;
      const newTag: SmartTag = { ...data.tag, article_count: 0 };
      tags = [...tags, newTag];
      expandedId = newTag.id;
      draft = toDraft(newTag);
      aiIncludeText = '';
      aiExcludeText = '';
      regexError = '';
      fieldErrors = {};
      deleteConfirmId = null;
      await tick();
      nameInputEl?.focus();
      nameInputEl?.select();
    } catch (err) {
      console.error('Failed to create tag:', err);
    }
  }

  function toggleExpand(tag: SmartTag) {
    if (expandedId === tag.id) {
      expandedId = null;
      draft = null;
      return;
    }
    expandedId = tag.id;
    draft = toDraft(tag);
    aiIncludeText = toArray(tag.ai_include_terms).join(', ');
    aiExcludeText = toArray(tag.ai_exclude_terms).join(', ');
    regexError = '';
    fieldErrors = {};
    deleteConfirmId = null;
    scopeSearch = { feed: '', folder: '' };
  }

  /** Per-field save: PUT one or more fields, merge response into the list. */
  async function saveFields(fields: Record<string, any>) {
    if (!draft) return;
    const tagId = draft.id;
    const prev = tags.find(t => t.id === tagId);
    const keys = Object.keys(fields);
    keys.forEach(k => { busyFields = { ...busyFields, [k]: true }; delete fieldErrors[k]; });
    try {
      const res = await apiFetch(`/api/tags/${tagId}`, {
        method: 'PUT',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(fields),
      });
      const data = await res.json();
      if (!res.ok) {
        const detail = data.detail || `Error ${res.status}`;
        keys.forEach(k => { fieldErrors = { ...fieldErrors, [k]: detail }; });
        // Revert the draft fields to the persisted values.
        keys.forEach(k => { if (prev && draft && draft.id === tagId) (draft as any)[k] = (prev as any)[k]; });
        return;
      }
      const updated = { ...prev, ...data.tag, article_count: prev?.article_count ?? 0 };
      tags = tags.map(t => (t.id === tagId ? updated : t));
      if (draft && draft.id === tagId) {
        Object.assign(draft, { ...updated, feed_scope: [...toArray(updated.feed_scope)], folder_scope: [...toArray(updated.folder_scope)] });
        if (fields.name !== undefined) {
          // Server may have replaced an empty/clashing name with a fallback.
          draft.name = updated.name;
        }
        if (fields.regex_pattern !== undefined) regexError = '';
      }
    } catch (err: any) {
      const message = err.message || 'Network error';
      keys.forEach(k => { fieldErrors = { ...fieldErrors, [k]: message }; });
    } finally {
      keys.forEach(k => { busyFields = { ...busyFields, [k]: false }; });
    }
  }

  function saveField(field: string, value: any) {
    return saveFields({ [field]: value });
  }

  function saveName() {
    if (!draft) return;
    const prev = tags.find(t => t.id === draft!.id);
    if (prev && (prev.name || '') === draft.name.trim()) return;
    saveField('name', draft.name.trim());
  }

  function saveColor() {
    if (!draft) return;
    saveField('color', draft.color);
  }

  function toggleLayer(key: string) {
    if (!draft) return;
    const layers = new Set((draft.enabled_layers || '').split(',').filter(Boolean));
    if (layers.has(key)) layers.delete(key); else layers.add(key);
    if (layers.size === 0) layers.add('manual');
    const arr = [...layers];
    draft.enabled_layers = arr.join(',');
    saveField('enabled_layers', arr);
  }

  function toggleFeedScope(sha256: string) {
    if (!draft) return;
    const cur = toArray(draft.feed_scope);
    const next = cur.includes(sha256) ? cur.filter(s => s !== sha256) : [...cur, sha256];
    draft.feed_scope = next;
    saveField('feed_scope', next.length ? next : null);
  }

  function toggleFolderScope(id: string) {
    if (!draft) return;
    const cur = toArray(draft.folder_scope);
    const next = cur.includes(id) ? cur.filter(s => s !== id) : [...cur, id];
    draft.folder_scope = next;
    saveField('folder_scope', next.length ? next : null);
  }

  function saveRegex() {
    if (!draft) return;
    const pattern = draft.regex_pattern?.trim() || null;
    if (pattern === null) {
      saveField('regex_pattern', null);
      return;
    }
    try {
      new RegExp(pattern);
    } catch (err: any) {
      regexError = err.message || 'Invalid regex';
      return;
    }
    regexError = '';
    saveField('regex_pattern', pattern);
  }

  function saveRegexFlags() {
    if (!draft) return;
    const flags = draft.regex_flags?.trim() || null;
    saveField('regex_flags', flags);
  }

  function saveAiTerms() {
    if (!draft) return;
    const parse = (str: string) => str.split(',').map(s => s.trim()).filter(Boolean);
    const inc = parse(aiIncludeText);
    const exc = parse(aiExcludeText);
    draft.ai_include_terms = inc;
    draft.ai_exclude_terms = exc;
    // One PUT with both fields avoids two interleaved saves (and resets the
    // centroid only once on the server).
    const fields: Record<string, any> = {};
    const prev = tags.find(t => t.id === draft!.id);
    if (JSON.stringify(toArray(prev?.ai_include_terms)) !== JSON.stringify(inc)) {
      fields.ai_include_terms = inc.length ? inc : null;
    }
    if (JSON.stringify(toArray(prev?.ai_exclude_terms)) !== JSON.stringify(exc)) {
      fields.ai_exclude_terms = exc.length ? exc : null;
    }
    if (Object.keys(fields).length) saveFields(fields);
  }

  function saveAiThreshold() {
    if (!draft) return;
    saveField('ai_threshold', Number(draft.ai_threshold));
  }

  function toggleNegate() {
    if (!draft) return;
    const next = draft.ai_negate_threshold == null ? 0.85 : null;
    draft.ai_negate_threshold = next;
    saveField('ai_negate_threshold', next);
  }

  function saveNegateThreshold(e: Event) {
    if (!draft) return;
    const val = parseFloat((e.target as HTMLInputElement).value);
    draft.ai_negate_threshold = val;
    saveField('ai_negate_threshold', val);
  }

  function saveReinforcement() {
    if (!draft) return;
    saveField('ai_reinforcement_enabled', draft.ai_reinforcement_enabled ? true : false);
  }

  async function setParent(value: number | null) {
    if (!draft) return;
    draft.parent_tag_id = value;
    await saveField('parent_tag_id', value);
  }

  async function detachChild(childId: number) {
    if (!draft) return;
    // Update the child tag, not this tag.
    const child = tags.find(t => t.id === childId);
    if (!child) return;
    busyFields = { ...busyFields, [`child-${childId}`]: true };
    try {
      const res = await apiFetch(`/api/tags/${childId}`, {
        method: 'PUT',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ parent_tag_id: null }),
      });
      const data = await res.json();
      if (res.ok) {
        tags = tags.map(t => (t.id === childId ? { ...t, ...data.tag, article_count: t.article_count ?? 0 } : t));
      }
    } finally {
      busyFields = { ...busyFields, [`child-${childId}`]: false };
    }
  }

  async function makeChild(childId: number) {
    if (!draft) return;
    busyFields = { ...busyFields, [`child-${childId}`]: true };
    try {
      const res = await apiFetch(`/api/tags/${childId}`, {
        method: 'PUT',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ parent_tag_id: draft.id }),
      });
      const data = await res.json();
      if (res.ok) {
        tags = tags.map(t => (t.id === childId ? { ...t, ...data.tag, article_count: t.article_count ?? 0 } : t));
      }
    } finally {
      busyFields = { ...busyFields, [`child-${childId}`]: false };
    }
  }

  async function triggerEvaluation() {
    evaluating = true;
    try {
      const res = await apiFetch('/api/tags/evaluate', { method: 'POST', credentials: 'include' });
      if (!res.ok) throw new Error(`Error ${res.status}`);
    } catch (err) {
      console.error('Failed to trigger evaluation:', err);
    } finally {
      setTimeout(() => { evaluating = false; }, 2000);
    }
  }

  function confirmDelete(id: number) {
    if (deleteConfirmId === id) {
      doDelete(id);
    } else {
      deleteConfirmId = id;
      setTimeout(() => { if (deleteConfirmId === id) deleteConfirmId = null; }, 4000);
    }
  }

  async function doDelete(id: number) {
    deleteConfirmId = null;
    try {
      const res = await apiFetch(`/api/tags/${id}`, { method: 'DELETE', credentials: 'include' });
      if (!res.ok) throw new Error(`Error ${res.status}`);
      if (expandedId === id) { expandedId = null; draft = null; }
      // Children of the deleted tag become roots (FK SET NULL) — refetch.
      await loadTags();
    } catch (err) {
      console.error('Failed to delete tag:', err);
    }
  }

  function filteredFeeds(): FeedInfo[] {
    const q = scopeSearch.feed.toLowerCase();
    return feeds.filter(f => !q || f.feed_title.toLowerCase().includes(q));
  }

  function filteredFolders(): FolderInfo[] {
    const q = scopeSearch.folder.toLowerCase();
    return folders.filter(f => !q || f.name.toLowerCase().includes(q));
  }
</script>

<div class="tab-panel">
	<div class="tags-header">
		<Tag size={18} class="tags-icon" />
		<div>
			<h2 class="section-title">{$t('tags.title')}</h2>
			<p class="section-desc tight">{$t('tags.subtitle')}</p>
		</div>
	</div>

	<div class="tags-actions">
		<button class="action-btn accent" use:ripple onclick={createTag}>
			<Plus size={14} />
			<span>{$t('tags.createTag')}</span>
		</button>
		<button class="action-btn" use:ripple onclick={triggerEvaluation} disabled={evaluating}>
			{#if evaluating}<span class="spinner"></span>
			{:else}<RefreshCw size={14} />{/if}
			<span>{$t('tags.evaluateNow')}</span>
		</button>
	</div>

	{#if loading}
		<div class="loading-state"><span class="spinner"></span></div>
	{:else if tags.length === 0}
		<div class="empty-state">
			<Tag size={32} class="empty-icon" />
			<p>{$t('tags.noTags')}</p>
		</div>
	{:else}
		<div class="tags-list">
			{#each buildTagTree() as node (node.tag.id)}
				{@const tag = node.tag}
				{@const expanded = expandedId === tag.id}
				<!-- svelte-ignore a11y_no_static_element_interactions, a11y_click_events_have_key_events, a11y_no_noninteractive_element_interactions -->
				<div
					class="tag-row"
					class:tag-row--open={expanded}
					style="padding-left: {12 + node.depth * 20}px"
					role="button"
					tabindex={0}
					onclick={() => toggleExpand(tag)}
					onkeydown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); toggleExpand(tag); } }}
				>
					{#if node.depth > 0}<CornerDownRight size={13} class="tag-branch" />{/if}
					<span class="tag-chevron" class:tag-chevron--open={expanded} aria-hidden="true">
						{#if expanded}<ChevronDown size={14} />{:else}<ChevronRight size={14} />{/if}
					</span>
					<span class="tag-dot" style="background: {tag.color || '#3b82f6'}"></span>
					<span class="tag-name" class:tag-name--unnamed={!tag.name?.trim()} class:tag-name--child={node.depth > 0}>{displayName(tag)}</span>
					{#each layerBadges(tag) as badge (badge.key)}
						<span
							class="layer-pill"
							class:layer-pill--inactive={badge.inactive}
							title={badge.inactive ? $t('tags.aiNotReady') : $t(`tags.layer_${badge.key}`)}
						>{badge.icon}</span>
					{/each}
					{#if tag.article_count && tag.article_count > 0}
						<span class="tag-count" title={$t('tags.articleCount', { values: { count: tag.article_count } })}>{tag.article_count}</span>
					{/if}
					{#if tag.centroid_manual_count > 0}
						<span class="tag-reinforcement" title={$t('tags.reinforcementTooltip', { values: { count: tag.centroid_manual_count } })}>
							{tag.centroid_manual_count}
						</span>
					{/if}
				</div>

				{#if expanded && draft}
					<div class="tag-detail">
						<!-- Identity -->
						<div class="identity-row">
							<input type="color" bind:value={draft.color} onchange={saveColor} class="color-input" title={$t('tags.colorLabel')} />
							<input
								type="text"
								bind:value={draft.name}
								onblur={saveName}
								onkeydown={(e) => { if (e.key === 'Enter') (e.currentTarget as HTMLInputElement).blur(); }}
								placeholder={$t('tags.namePlaceholder')}
								class="name-input"
								class:input-busy={busyFields.name}
								bind:this={nameInputEl}
							/>
						</div>

						<!-- Hierarchy -->
						<div class="detail-section">
							<p class="kicker">{$t('tags.hierarchy')}</p>
							<p class="hint">{$t('tags.parentHint')}</p>

							<label class="field">
								<span class="field-label">{$t('tags.parentLabel')}</span>
								<select
									class="select-input"
									class:input-busy={busyFields.parent_tag_id}
									value={draft.parent_tag_id ?? ''}
									onchange={(e) => { const v = (e.currentTarget as HTMLSelectElement).value; setParent(v === '' ? null : Number(v)); }}
								>
									<option value="">{$t('tags.parentNone')}</option>
									{#each buildTagTree() as pn (pn.tag.id)}
										<option value={pn.tag.id} disabled={parentDisabled(pn.tag)}>
											{'\u00A0\u00A0'.repeat(pn.depth)}{pn.tag.name?.trim() || pn.tag.id}
										</option>
									{/each}
								</select>
							</label>

							{#if childrenOf(tag.id).length > 0}
								<div class="field">
									<span class="field-label">{$t('tags.childTags')}</span>
									<div class="child-chips">
										{#each childrenOf(tag.id) as child (child.id)}
											<span class="child-chip">
												<span class="child-dot" style="background: {child.color || '#3b82f6'}"></span>
												{displayName(child)}
												<button class="child-remove" onclick={(e) => { e.stopPropagation(); detachChild(child.id); }} disabled={busyFields[`child-${child.id}`]} aria-label={$t('tags.removeTag')}>
													{#if busyFields[`child-${child.id}`]}<span class="mini-spinner"></span>{:else}<X size={11} />{/if}
												</button>
											</span>
										{/each}
									</div>
								</div>
							{/if}

							{#if tags.some(childEligible)}
								<label class="field">
									<span class="field-label">{$t('tags.addChild')}</span>
									<select
										class="select-input"
										value=""
										onchange={(e) => { const v = (e.currentTarget as HTMLSelectElement).value; if (v) makeChild(Number(v)); e.currentTarget.value = ''; }}
									>
										<option value="">{$t('tags.addChild')}</option>
										{#each tags.filter(childEligible) as t2 (t2.id)}
											<option value={t2.id}>{t2.name?.trim() || t2.id}</option>
										{/each}
									</select>
								</label>
							{/if}
						</div>

						<!-- Tagging layers -->
						<div class="detail-section">
							<p class="kicker">{$t('tags.layersLabel')}</p>

							<div class="layer-chips">
								{#each ['feed', 'folder', 'regex', 'ai'] as layer (layer)}
									<button
										class="layer-chip"
										class:layer-chip--on={hasLayer(layer)}
										onclick={() => toggleLayer(layer)}
										title={$t(`tags.layer_${layer}`)}
									>
										{$t(`tags.layer_${layer}`)}
									</button>
								{/each}
							</div>

							{#if hasLayer('feed')}
								<div class="layer-section">
									<div class="search-row">
										<Search size={13} />
										<input type="text" bind:value={scopeSearch.feed} placeholder={$t('tags.search')} class="search-input" />
									</div>
									<div class="scope-list">
										{#each filteredFeeds() as f (f.feed_sha256)}
											<label class="scope-item">
												<input type="checkbox" checked={toArray(draft.feed_scope).includes(f.feed_sha256)} onchange={() => toggleFeedScope(f.feed_sha256)} />
												<span class="scope-name">{f.feed_title}</span>
											</label>
										{/each}
										{#if filteredFeeds().length === 0}<p class="scope-empty">{$t('tags.noFeedsFound')}</p>{/if}
									</div>
								</div>
							{/if}

							{#if hasLayer('folder')}
								<div class="layer-section">
									<div class="search-row">
										<Search size={13} />
										<input type="text" bind:value={scopeSearch.folder} placeholder={$t('tags.search')} class="search-input" />
									</div>
									<div class="scope-list">
										{#each filteredFolders() as f (f.id)}
											<label class="scope-item">
												<input type="checkbox" checked={toArray(draft.folder_scope).includes(f.id)} onchange={() => toggleFolderScope(f.id)} />
												<span class="scope-name">{f.name}</span>
											</label>
										{/each}
										{#if filteredFolders().length === 0}<p class="scope-empty">{$t('tags.noFoldersFound')}</p>{/if}
									</div>
								</div>
							{/if}

							{#if hasLayer('regex')}
								<div class="layer-section">
									<div class="field-row">
										<label class="field grow">
											<span class="field-label">{$t('tags.regexPattern')}</span>
											<input type="text" bind:value={draft.regex_pattern} onblur={saveRegex} placeholder="e.g. AI|artificial.?intellig" class="text-input mono" />
										</label>
										<label class="field short">
											<span class="field-label">{$t('tags.regexFlags')}</span>
											<input type="text" bind:value={draft.regex_flags} onblur={saveRegexFlags} placeholder="i" maxlength={4} class="text-input mono" />
										</label>
									</div>
									{#if regexError}<p class="error-text">{regexError}</p>{/if}
									{#if fieldErrors.regex_pattern}<p class="error-text">{fieldErrors.regex_pattern}</p>{/if}
									<p class="hint">{$t('tags.regexFlagsHint')}</p>
								</div>
							{/if}

							{#if hasLayer('ai')}
								<div class="layer-section">
									<label class="field">
										<span class="field-label">{$t('tags.aiInclude')}</span>
										<input type="text" bind:value={aiIncludeText} onblur={saveAiTerms} placeholder={$t('tags.aiIncludePlaceholder')} class="text-input" />
									</label>
									{#if !aiIncludeText.trim()}
										<p class="hint hint-warn">{$t('tags.aiNotReady')}</p>
									{/if}
									<label class="field">
										<span class="field-label">{$t('tags.aiExclude')}</span>
										<input type="text" bind:value={aiExcludeText} onblur={saveAiTerms} placeholder={$t('tags.aiExcludePlaceholder')} class="text-input" />
									</label>
									<label class="field">
										<span class="field-label">{$t('tags.aiThreshold')} ({Math.round((draft.ai_threshold ?? 0.65) * 100)}%)</span>
										<input type="range" min="0.3" max="0.95" step="0.05" value={draft.ai_threshold ?? 0.65} onchange={(e) => { draft!.ai_threshold = parseFloat(e.currentTarget.value); saveAiThreshold(); }} class="threshold-slider" />
									</label>
									<label class="field">
										<span class="field-label">{$t('tags.aiNegateThreshold')} {#if draft.ai_negate_threshold != null}({Math.round(draft.ai_negate_threshold * 100)}%){/if}</span>
										<div class="negate-row">
											<input type="range" min="0.5" max="0.99" step="0.01" value={draft.ai_negate_threshold ?? 0.85} onchange={saveNegateThreshold} disabled={draft.ai_negate_threshold == null} class="threshold-slider" />
											<label class="toggle-label">
												<input type="checkbox" checked={draft.ai_negate_threshold != null} onchange={toggleNegate} />
												<span class="toggle-text">{draft.ai_negate_threshold != null ? $t('tags.on') : $t('tags.off')}</span>
											</label>
										</div>
									</label>
									<label class="toggle-label">
										<input type="checkbox" bind:checked={draft.ai_reinforcement_enabled} onchange={saveReinforcement} />
										<span class="toggle-text">{$t('tags.aiReinforcement')}</span>
									</label>
								</div>
							{/if}
						</div>

						<!-- Danger -->
						<div class="danger-row">
							<button
								class="delete-btn"
								class:delete-btn--confirm={deleteConfirmId === tag.id}
								onclick={() => confirmDelete(tag.id)}
							>
								<Trash2 size={13} />
								<span>{deleteConfirmId === tag.id ? $t('tags.sure') : $t('tags.delete')}</span>
							</button>
						</div>
					</div>
				{/if}
			{/each}
		</div>
	{/if}
</div>

<style>
	.tab-panel { display: flex; flex-direction: column; gap: 16px; padding-top: 12px; }
	.section-title { font-size: 16px; font-weight: 700; color: var(--color-base-content); margin: 0; }
	.section-desc { font-size: 13px; line-height: 1.45; color: color-mix(in oklch, var(--color-base-content) 50%, transparent); margin: -8px 0 0; }
	.section-desc.tight { margin-top: 2px; }
	.error-text { font-size: 12px; color: var(--color-error); margin: 2px 0 0; }

	.tags-header { display: flex; align-items: flex-start; gap: 12px; }
	.tags-header :global(.tags-icon) { color: var(--color-accent); margin-top: 2px; flex-shrink: 0; }

	.tags-actions { display: flex; gap: 8px; flex-wrap: wrap; }
	.action-btn {
		display: inline-flex; align-items: center; justify-content: center; gap: 6px;
		padding: 10px 16px; border-radius: var(--ui-radius-sm); border: 1px solid var(--color-base-300);
		background: transparent; color: var(--color-base-content); cursor: pointer;
		font-size: 13px; font-weight: 600; transition: all 130ms ease;
		position: relative; overflow: hidden;
	}
	.action-btn:hover { background: var(--color-base-200); }
	.action-btn:active { transform: scale(0.97); }
	.action-btn.accent { border-color: var(--color-accent); color: var(--color-accent); }
	.action-btn.accent:hover { background: color-mix(in oklch, var(--color-accent) 10%, transparent); }
	.action-btn:disabled { opacity: 0.6; cursor: not-allowed; }

	.spinner {
		width: 16px; height: 16px;
		border: 2px solid color-mix(in oklch, var(--color-base-content) 20%, transparent);
		border-top-color: var(--color-base-content); border-radius: 50%;
		animation: spin 0.6s linear infinite;
	}
	@keyframes spin { to { transform: rotate(360deg); } }

	.loading-state { display: flex; justify-content: center; padding: 32px; }

	.empty-state { display: flex; flex-direction: column; align-items: center; gap: 12px; padding: 32px; text-align: center; }
	.empty-state :global(.empty-icon) { color: color-mix(in oklch, var(--color-base-content) 25%, transparent); }
	.empty-state p { font-size: 13px; color: color-mix(in oklch, var(--color-base-content) 50%, transparent); }

	/* ── List ────────────────────────────────────────────────────────────────── */
	.tags-list { display: flex; flex-direction: column; border: 1px solid var(--ui-border-color, var(--color-base-300)); border-radius: var(--ui-radius-lg); overflow: hidden; background: var(--color-base-100); }
	.tag-row {
		display: flex; align-items: center; gap: 8px;
		padding: 11px 14px; padding-right: 14px;
		border-bottom: 1px solid var(--color-base-300);
		cursor: pointer; transition: background 130ms ease;
		-webkit-tap-highlight-color: transparent;
	}
	.tag-row:hover { background: color-mix(in oklch, var(--color-base-content) 4%, transparent); }
	.tag-row--open { background: color-mix(in oklch, var(--color-base-content) 5%, transparent); }
	.tag-row:last-of-type { border-bottom: none; }
	.tag-row :global(.tag-branch) { color: var(--ui-text-faint); flex-shrink: 0; }
	.tag-chevron { color: color-mix(in oklch, var(--color-base-content) 35%, transparent); flex-shrink: 0; display: inline-flex; }
	.tag-dot { width: 12px; height: 12px; border-radius: 50%; flex-shrink: 0; box-shadow: inset 0 0 0 1px rgb(0 0 0 / 12%); }
	.tag-name { font-size: 13px; font-weight: 500; color: var(--color-base-content); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
	.tag-name--child { font-weight: 400; }
	.tag-name--unnamed { font-style: italic; color: color-mix(in oklch, var(--color-base-content) 45%, transparent); }
	.layer-pill {
		font-size: 9px; font-weight: 700; line-height: 1; padding: 2px 5px;
		border-radius: var(--ui-radius-full); flex-shrink: 0;
		border: 1px solid var(--ui-border-color, var(--color-base-300));
		color: color-mix(in oklch, var(--color-base-content) 55%, transparent);
		background: transparent; cursor: default;
	}
	.layer-pill--inactive { opacity: 0.45; }
	.tag-count { font-size: 10px; font-weight: 600; line-height: 1; padding: 3px 6px; border-radius: var(--ui-radius-full); flex-shrink: 0; background: color-mix(in oklch, var(--color-base-content) 8%, transparent); color: color-mix(in oklch, var(--color-base-content) 55%, transparent); cursor: default; }
	.tag-reinforcement { font-size: 9px; font-weight: 700; line-height: 1; padding: 3px 6px; border-radius: var(--ui-radius-full); background: color-mix(in oklch, var(--color-accent) 15%, transparent); color: var(--color-accent); flex-shrink: 0; cursor: default; }

	/* ── Expanded detail panel ───────────────────────────────────────────────── */
	.tag-detail {
		border-bottom: 1px solid var(--color-base-300);
		background: color-mix(in oklch, var(--color-base-content) 3%, transparent);
		padding: 14px 16px 16px;
		display: flex; flex-direction: column; gap: 16px;
		animation: panel-in 160ms ease;
	}
	@keyframes panel-in { from { opacity: 0; transform: translateY(-3px); } to { opacity: 1; transform: none; } }
	@media (prefers-reduced-motion: reduce) {
		.tag-detail { animation: none; }
	}

	.identity-row { display: flex; align-items: center; gap: 10px; }
	.color-input { width: 40px; height: 34px; border: 1px solid var(--color-base-300); border-radius: var(--ui-radius-xs); cursor: pointer; padding: 2px; background: transparent; flex-shrink: 0; }
	.name-input {
		flex: 1; min-width: 0;
		padding: 8px 12px; border: 1px solid var(--color-base-300); border-radius: var(--ui-radius-sm);
		background: var(--color-base-100); color: var(--color-base-content); font-size: 14px; font-weight: 600;
		outline: none; transition: border-color 150ms;
	}
	.name-input:focus { border-color: var(--color-accent); }

	.detail-section { display: flex; flex-direction: column; gap: 10px; }
	.kicker { font-size: 10px; text-transform: uppercase; letter-spacing: 0.07em; font-weight: 700; color: color-mix(in oklch, var(--color-base-content) 40%, transparent); margin: 0; }
	.hint { font-size: 11px; line-height: 1.4; color: var(--ui-text-faint); margin: -4px 0 0; }
	.hint-warn { color: var(--color-warning); margin: 0; }

	.field { display: flex; flex-direction: column; gap: 4px; font-size: 12px; font-weight: 600; color: color-mix(in oklch, var(--color-base-content) 60%, transparent); min-width: 0; }
	.field-label { font-weight: 600; }
	.field-row { display: flex; gap: 8px; align-items: flex-end; }
	.field.grow { flex: 1; }
	.field.short { width: 72px; flex-shrink: 0; }

	.select-input, .text-input {
		padding: 8px 12px; border: 1px solid var(--color-base-300); border-radius: var(--ui-radius-sm);
		background: var(--color-base-100); color: var(--color-base-content); font-size: 13px;
		outline: none; transition: border-color 150ms; width: 100%;
	}
	.select-input:focus, .text-input:focus { border-color: var(--color-accent); }
	.text-input.mono { font-family: monospace; font-size: 12px; }
	.input-busy { opacity: 0.6; }

	.child-chips { display: flex; flex-wrap: wrap; gap: 6px; }
	.child-chip {
		display: inline-flex; align-items: center; gap: 6px;
		font-size: 12px; font-weight: 500; color: var(--color-base-content);
		padding: 4px 6px 4px 10px; border-radius: var(--ui-radius-full);
		border: 1px solid var(--ui-border-color, var(--color-base-300));
		background: var(--color-base-100);
	}
	.child-dot { width: 9px; height: 9px; border-radius: 50%; flex-shrink: 0; }
	.child-remove { display: inline-flex; align-items: center; justify-content: center; width: 18px; height: 18px; border-radius: 50%; border: none; background: transparent; color: color-mix(in oklch, var(--color-base-content) 40%, transparent); cursor: pointer; transition: all 120ms; }
	.child-remove:hover { background: color-mix(in oklch, var(--color-error) 12%, transparent); color: var(--color-error); }
	.mini-spinner { width: 10px; height: 10px; border: 2px solid color-mix(in oklch, var(--color-base-content) 20%, transparent); border-top-color: currentColor; border-radius: 50%; animation: spin 0.6s linear infinite; }

	.layer-chips { display: flex; flex-wrap: wrap; gap: 6px; }
	.layer-chip {
		font-size: 11px; font-weight: 600; padding: 5px 10px;
		border-radius: var(--ui-radius-full); border: 1px solid var(--ui-border-color, var(--color-base-300));
		background: transparent; color: color-mix(in oklch, var(--color-base-content) 60%, transparent);
		cursor: pointer; transition: all 130ms ease;
	}
	.layer-chip:hover { background: var(--color-base-200); color: var(--color-base-content); }
	.layer-chip--on { background: color-mix(in oklch, var(--color-accent) 14%, transparent); border-color: var(--color-accent); color: var(--color-accent); }
	.layer-chip--on:hover { background: color-mix(in oklch, var(--color-accent) 22%, transparent); color: var(--color-accent); }

	.layer-section { display: flex; flex-direction: column; gap: 10px; padding: 10px 12px; border: 1px solid var(--color-base-300); border-radius: var(--ui-radius-sm); background: var(--color-base-100); }

	.search-row {
		display: flex; align-items: center; gap: 6px;
		border: 1px solid var(--color-base-300); border-radius: var(--ui-radius-xs);
		padding: 5px 8px; color: color-mix(in oklch, var(--color-base-content) 40%, transparent);
	}
	.search-input { border: none; outline: none; background: transparent; color: var(--color-base-content); font-size: 12px; flex: 1; min-width: 0; }

	.scope-list { display: flex; flex-direction: column; gap: 4px; max-height: 160px; overflow-y: auto; border: 1px solid var(--color-base-300); border-radius: var(--ui-radius-xs); padding: 8px; }
	.scope-item { display: flex; align-items: center; gap: 8px; font-size: 12px; cursor: pointer; color: var(--color-base-content); }
	.scope-item input { accent-color: var(--color-accent); }
	.scope-name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
	.scope-empty { font-size: 12px; color: color-mix(in oklch, var(--color-base-content) 40%, transparent); margin: 0; }

	.negate-row { display: flex; align-items: center; gap: 10px; }
	.negate-row .threshold-slider { flex: 1; }

	.toggle-label { display: inline-flex; align-items: center; gap: 6px; cursor: pointer; font-size: 12px; font-weight: 500; color: var(--color-base-content); white-space: nowrap; width: fit-content; }
	.toggle-label input { accent-color: var(--color-accent); }
	.toggle-text { font-size: 11px; color: color-mix(in oklch, var(--color-base-content) 55%, transparent); }

	.danger-row { display: flex; justify-content: flex-end; padding-top: 2px; }
	.delete-btn {
		display: inline-flex; align-items: center; gap: 6px;
		font-size: 12px; font-weight: 600; padding: 7px 12px;
		border-radius: var(--ui-radius-sm); border: 1px solid var(--color-base-300);
		background: transparent; color: color-mix(in oklch, var(--color-base-content) 55%, transparent);
		cursor: pointer; transition: all 130ms ease;
	}
	.delete-btn:hover { border-color: var(--color-error); color: var(--color-error); background: color-mix(in oklch, var(--color-error) 8%, transparent); }
	.delete-btn--confirm { border-color: var(--color-error); color: var(--color-error); background: color-mix(in oklch, var(--color-error) 10%, transparent); }

	.threshold-slider { -webkit-appearance: none; appearance: none; width: 100%; height: 4px; background: var(--color-base-300); border-radius: var(--ui-radius-full); outline: none; cursor: pointer; }
	.threshold-slider::-webkit-slider-thumb { -webkit-appearance: none; appearance: none; width: 16px; height: 16px; border-radius: 50%; background: var(--color-accent); cursor: pointer; }
	.threshold-slider::-moz-range-thumb { width: 16px; height: 16px; border-radius: 50%; background: var(--color-accent); cursor: pointer; border: none; }
</style>
