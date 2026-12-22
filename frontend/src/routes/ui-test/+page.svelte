<script lang="ts">
	import { onMount } from 'svelte';
	import { browser } from '$app/environment';
	import Button from '$lib/components/ui/Button.svelte';
	import {
		applyDesignMode,
		uiDesignMode,
		MODE_PRESETS,
		type DesignMode,
	} from '$lib/stores/designMode';
	import { applyTheme, applyFont, type FontCategory } from '$lib/utils/appearance';
	import {
		applyRadiusSurfaces,
		applyRadiusControls,
		applyRadiusChips,
		applyGlass,
		applyAccent,
		applyBorder,
		applyPageBg,
		getSavedPageBg,
		applySurfaceFill,
		getSavedSurfaceFill,
		applyFieldFillOpacity,
		applyBorderStrength,
		applyShadowStrength,
		uiRadiusSurface,
		uiRadiusControl,
		uiRadiusChip,
		uiSurfaceFill,
		uiFieldFillOpacity,
		uiBorderStrength,
		uiShadowStrength,
		FIELD_OPACITY_DEFAULT,
		BORDER_STRENGTH_DEFAULT,
		SHADOW_STRENGTH_DEFAULT,
		type SurfaceFill,
		type PageBg,
		uiGlass,
		uiAccent,
		uiBorderOn,
		uiBorderWidth,
		RADIUS_SURFACE_MAX,
		RADIUS_CONTROL_MAX,
		RADIUS_CHIP_MAX,
	} from '$lib/stores/uiPrefs';
	import {
		Tag,
		Heart,
		Bookmark,
		ArrowUpRight,
		Search,
		Info,
		CircleCheck,
		TriangleAlert,
		CircleX,
		Inbox,
		Rss,
		FolderOpen,
		ChevronDown,
		X,
		GripVertical,
		MoreHorizontal,
		Plus,
		ThumbsDown,
	} from '@lucide/svelte';

	/* ── Lab controls ──────────────────────────────────────────────────────
	   Every control writes to the same stores + apply functions the Settings
	   → Appearance screens use, so tweaks made here are real preferences.

	   Override doctrine: saved Appearance choices (fonts, radii, page-bg,
	   accent) always beat the design-mode presets. The lab therefore
	   force-previews the full preset on mode switches (inline, never
	   persisted) and surfaces the override count with a reset, so the page
	   always visibly responds. */

	/** Saved localStorage keys that override the design-mode presets. */
	const OVERRIDE_KEYS = [
		'font-page-title',
		'font-post-title',
		'font-article-body',
		'font-ui',
		'ui-radius-surface',
		'ui-radius-control',
		'ui-radius-chip',
		'ui-radius', // legacy single-knob key
		'ui-page-bg',
		'ui-accent',
		'ui-surface-fill',
		'ui-field-fill-opacity',
		'ui-border-strength',
		'ui-shadow-strength',
	];

	const FONT_CATEGORIES: FontCategory[] = ['page-title', 'post-title', 'article-body', 'ui'];

	const THEMES: Array<{ id: string; label: string }> = [
		{ id: 'berga-black', label: 'Light' },
		{ id: 'berga', label: 'Dark' },
		{ id: 'system', label: 'System' },
	];

	const PAGE_BGS: PageBg[] = ['theme', 'white', 'berga-white', 'berga-gray', 'dark', 'amoled'];

	const FILLS: Array<{ id: SurfaceFill; label: string }> = [
		{ id: 'gray', label: 'Gray' },
		{ id: 'soft', label: 'Soft' },
		{ id: 'white', label: 'White' },
		{ id: 'login', label: 'Login' },
		{ id: 'transparent', label: 'Flat' },
	];

	let theme = $state('berga');
	let pageBg = $state<PageBg>('theme');
	let overrideCount = $state(0);
	let demoSwitch = $state(true);
	let demoSeg = $state('grid');
	let resolved = $state<Record<string, string>>({});

	function refreshOverrideCount() {
		overrideCount = browser
			? OVERRIDE_KEYS.filter((k) => localStorage.getItem(k) !== null).length
			: 0;
	}

	/** Switch the design language and always preview its full preset. */
	function setMode(mode: DesignMode) {
		applyDesignMode(mode, true);
		// Saved font/radius overrides would silently skip the presets above —
		// force-apply them inline (persist=false keeps the user's saved
		// choices intact for the rest of the app).
		const preset = MODE_PRESETS[mode];
		for (const category of FONT_CATEGORIES) applyFont(category, preset.fonts[category]);
		uiRadiusSurface.set(preset.radiusSurface);
		uiRadiusControl.set(preset.radiusControl);
		applyRadiusSurfaces(preset.radiusSurface);
		applyRadiusControls(preset.radiusControl);
		refreshOverrideCount();
	}

	/** Theme switches clear any page-bg override so the palette follows. */
	function setTheme(next: string) {
		theme = next;
		applyPageBg('theme', true);
		pageBg = 'theme';
		applyTheme(next, true);
		refreshOverrideCount();
	}

	function setPageBg(next: PageBg) {
		pageBg = next;
		applyPageBg(next, true);
		if (next === 'theme') {
			// Restore the palette from the preferred theme — data-theme may
			// have been flipped by a previous explicit page-bg.
			applyTheme(theme, true);
		} else {
			// Explicit page-bg values flip data-theme themselves — keep the
			// theme segment honest.
			theme = next === 'dark' || next === 'amoled' ? 'berga' : 'berga-black';
		}
		refreshOverrideCount();
	}

	/** Clear every saved override and re-apply the current theme + mode. */
	function resetOverrides() {
		for (const k of OVERRIDE_KEYS) localStorage.removeItem(k);
		uiAccent.set(null);
		applyAccent(null, false);
		applyPageBg('theme', false);
		pageBg = 'theme';
		applyTheme(theme, false);
		uiSurfaceFill.set('gray');
		applySurfaceFill('gray', false);
		uiFieldFillOpacity.set(FIELD_OPACITY_DEFAULT);
		applyFieldFillOpacity(FIELD_OPACITY_DEFAULT, false);
		uiBorderStrength.set(BORDER_STRENGTH_DEFAULT);
		applyBorderStrength(BORDER_STRENGTH_DEFAULT, false);
		uiShadowStrength.set(SHADOW_STRENGTH_DEFAULT);
		applyShadowStrength(SHADOW_STRENGTH_DEFAULT, false);
		setMode($uiDesignMode);
		refreshOverrideCount();
	}

	function pushBorder() {
		applyBorder($uiBorderOn, $uiBorderWidth, null, true);
	}

	function pushGlass() {
		applyGlass($uiGlass, true);
	}

	function pushAccent(hex: string | null) {
		applyAccent(hex, true);
	}

	function pushFill(v: SurfaceFill) {
		uiSurfaceFill.set(v);
		applySurfaceFill(v, true);
		// The login recipe is base-200 @ 50% wash — pin the opacity knob to
		// complete the look when this preset is chosen.
		if (v === 'login') {
			uiFieldFillOpacity.set(50);
			applyFieldFillOpacity(50, true);
		}
	}

	function pushFillOpacity() {
		applyFieldFillOpacity($uiFieldFillOpacity, true);
	}

	function pushBorderStrength() {
		applyBorderStrength($uiBorderStrength, true);
	}

	function pushShadowStrength() {
		applyShadowStrength($uiShadowStrength, true);
	}

	/* Resolved token values, displayed under each palette swatch. */
	const swatches: Array<{ v: string; name: string; note: string }> = [
		{ v: '--color-base-100', name: 'base-100', note: 'page surface' },
		{ v: '--color-base-200', name: 'base-200', note: 'raised fill' },
		{ v: '--color-base-300', name: 'base-300', note: 'active fill' },
		{ v: '--color-base-content', name: 'base-content', note: 'body copy' },
		{ v: '--color-accent', name: 'accent', note: 'the single accent' },
		{ v: '--color-accent-content', name: 'accent-content', note: 'text on accent' },
		{ v: '--color-accent-soft', name: 'accent-soft', note: 'accent wash' },
		{ v: '--color-accent-line', name: 'accent-line', note: 'accent border' },
		{ v: '--ui-accent-secondary', name: 'accent-secondary', note: 'cool companion' },
		{ v: '--color-info', name: 'info', note: 'semantic' },
		{ v: '--color-success', name: 'success', note: 'semantic' },
		{ v: '--color-warning', name: 'warning', note: 'semantic' },
		{ v: '--color-error', name: 'error', note: 'semantic' },
		{ v: '--ui-border-color', name: 'ui-border', note: 'structural border' },
		{ v: '--ui-hairline', name: 'ui-hairline', note: 'list separators' },
	];

	function readResolved(): Record<string, string> {
		if (typeof document === 'undefined') return {};
		const cs = getComputedStyle(document.documentElement);
		return Object.fromEntries(swatches.map((s) => [s.v, cs.getPropertyValue(s.v).trim()]));
	}

	onMount(() => {
		theme = localStorage.getItem('preferred-theme') ?? 'berga';
		pageBg = getSavedPageBg();
		refreshOverrideCount();
		resolved = readResolved();
	});

	const toc = [
		['typography', 'Typography'],
		['color', 'Color'],
		['buttons', 'Buttons'],
		['pills', 'Pills'],
		['cards', 'Cards'],
		['rows', 'Rows'],
		['forms', 'Forms'],
		['feedback', 'Feedback'],
		['relief', 'Relief'],
		['glass', 'Glass'],
		['motion', 'Motion'],
		['filterbar', 'Filters'],
		['covers', 'Covers'],
		['followers', 'Followers'],
		['search', 'Search'],
		['composite', 'Composite'],
	] as const;
</script>

<svelte:head>
	<title>UI Test · Berga</title>
</svelte:head>

<div class="sheet">
	<!-- ══ Lab control bar ═══════════════════════════════════════════════ -->
	<div class="lab-bar">
		<div class="lab-bar-inner">
			<div class="lab-group">
				<span class="lab-label">Mode</span>
				<div class="seg" role="group" aria-label="Design mode">
					{#each (['elegant', 'modern'] as const) as m (m)}
						<button
							type="button"
							aria-pressed={$uiDesignMode === m}
							onclick={() => setMode(m)}
						>
							{m}
						</button>
					{/each}
				</div>
			</div>

			<div class="lab-group">
				<span class="lab-label">Theme</span>
				<div class="seg" role="group" aria-label="Theme">
					{#each THEMES as t (t.id)}
						<button type="button" aria-pressed={theme === t.id} onclick={() => setTheme(t.id)}>
							{t.label}
						</button>
					{/each}
				</div>
			</div>

			<div class="lab-group">
				<span class="lab-label">Page bg</span>
				<select
					class="lab-select"
					value={pageBg}
					onchange={(e) => setPageBg(e.currentTarget.value as PageBg)}
					aria-label="Page background"
				>
					{#each PAGE_BGS as v (v)}
						<option value={v}>{v === 'theme' ? 'follow theme' : v}</option>
					{/each}
				</select>
			</div>

			<div class="lab-group">
				<span class="lab-label">Borders</span>
				<button
					type="button"
					class="switch"
					aria-pressed={$uiBorderOn}
					aria-label="Structural borders"
					onclick={() => {
						$uiBorderOn = !$uiBorderOn;
						pushBorder();
					}}
				></button>
				<input
					type="range"
					class="lab-range"
					min="1"
					max="3"
					bind:value={$uiBorderWidth}
					onchange={pushBorder}
					aria-label="Border width"
				/>
			</div>

			<div class="lab-group">
				<span class="lab-label">Glass</span>
				<button
					type="button"
					class="switch"
					aria-pressed={$uiGlass}
					aria-label="Frosted glass"
					onclick={() => {
						$uiGlass = !$uiGlass;
						pushGlass();
					}}
				></button>
			</div>

			<div class="lab-group">
				<span class="lab-label">Radius</span>
				<label class="lab-slider">
					<span>Surface</span>
					<input
						type="range"
						min="0"
						max={RADIUS_SURFACE_MAX}
						bind:value={$uiRadiusSurface}
						onchange={() => applyRadiusSurfaces($uiRadiusSurface, true)}
					/>
				</label>
				<label class="lab-slider">
					<span>Control</span>
					<input
						type="range"
						min="0"
						max={RADIUS_CONTROL_MAX}
						bind:value={$uiRadiusControl}
						onchange={() => applyRadiusControls($uiRadiusControl, true)}
					/>
				</label>
				<label class="lab-slider">
					<span>Chip</span>
					<input
						type="range"
						min="0"
						max={RADIUS_CHIP_MAX}
						bind:value={$uiRadiusChip}
						onchange={() => applyRadiusChips($uiRadiusChip, true)}
					/>
				</label>
			</div>

			<div class="lab-group">
				<span class="lab-label">Accent</span>
				<input
					type="color"
					class="lab-color"
					value={$uiAccent ?? '#dec83b'}
					oninput={(e) => {
						uiAccent.set(e.currentTarget.value);
						pushAccent(e.currentTarget.value);
					}}
					aria-label="Accent color"
				/>
				<button
					type="button"
					class="lab-reset"
					onclick={() => {
						uiAccent.set(null);
						pushAccent(null);
					}}>Reset</button
				>
			</div>

			<div class="lab-group">
				<span class="lab-label">Fill</span>
				<div class="seg" role="group" aria-label="Surface fill">
					{#each FILLS as f (f.id)}
						<button
							type="button"
							aria-pressed={$uiSurfaceFill === f.id}
							onclick={() => pushFill(f.id)}
						>
							{f.label}
						</button>
					{/each}
				</div>
				<label class="lab-slider">
					<span>Opacity</span>
					<input
						type="range"
						min="0"
						max="100"
						bind:value={$uiFieldFillOpacity}
						onchange={pushFillOpacity}
					/>
				</label>
			</div>

			<div class="lab-group">
				<span class="lab-label">Relief</span>
				<label class="lab-slider">
					<span>Border</span>
					<input
						type="range"
						min="10"
						max="40"
						bind:value={$uiBorderStrength}
						onchange={pushBorderStrength}
					/>
				</label>
				<label class="lab-slider">
					<span>Shadow</span>
					<input
						type="range"
						min="0.5"
						max="2"
						step="0.1"
						bind:value={$uiShadowStrength}
						onchange={pushShadowStrength}
					/>
				</label>
			</div>

			<div class="lab-group">
				<span class="lab-label">Saved</span>
				<span class="ui-pill" class:lab-warn={overrideCount > 0}>
					{overrideCount === 0 ? 'no overrides' : `${overrideCount} override${overrideCount === 1 ? '' : 's'}`}
				</span>
				<button type="button" class="lab-reset" onclick={resetOverrides}>Reset</button>
			</div>
		</div>
	</div>

	<div class="content">
		<!-- ══ Hero ══════════════════════════════════════════════════════════ -->
		<header class="hero">
			<p class="ui-kicker">Berga design system</p>
			<h1 class="hero-title">Dashboard UI Test</h1>
			<p class="hero-sub">
				Every primitive, tone and relief in one panorama — the living reference for the
				application's interface language.
			</p>
			<div class="hero-pills">
				<span class="ui-pill ui-pill--accent">{$uiDesignMode} mode</span>
				<span class="ui-pill">{theme} theme</span>
				<span class="ui-pill">page bg {pageBg === 'theme' ? 'follows theme' : pageBg}</span>
				<span class="ui-pill">
					surface {$uiRadiusSurface} · control {$uiRadiusControl} · chip
					{$uiRadiusChip === 0 ? 'auto' : $uiRadiusChip}
				</span>
				<span class="ui-pill">border {$uiBorderOn ? 'on' : 'off'}</span>
				<span class="ui-pill">glass {$uiGlass ? 'on' : 'off'}</span>
				<span class="ui-pill">
					fill {$uiSurfaceFill} {$uiFieldFillOpacity}% · border {$uiBorderStrength}% · shadow
					×{$uiShadowStrength}
				</span>
				<span class="ui-pill" class:lab-warn={overrideCount > 0}>
					{overrideCount === 0 ? 'no saved overrides' : `${overrideCount} saved override${overrideCount === 1 ? '' : 's'}`}
				</span>
			</div>
			<p class="hero-note text-faint">
				Doctrinal reminder: saved Appearance choices (fonts, radii, page-bg, accent) always
				beat the mode presets — after a reload they win again. Mode buttons here preview the
				full preset; use Reset in the bar to clear saved overrides.
			</p>
			<nav class="toc" aria-label="Sections">
				{#each toc as [id, label] (id)}
					<a class="ui-pill toc-chip" href="#{id}">{label}</a>
				{/each}
			</nav>
		</header>

		<!-- ══ 01 Typography ═════════════════════════════════════════════════ -->
		<section id="typography" class="section">
			<div class="section-head">
				<span class="section-num">01</span>
				<h2>Typography</h2>
			</div>
			<p class="note">
				Set like a publication: serif display faces for titles, a quiet sans for controls.
				Each role has its own token — <code>--font-page-title</code>,
				<code>--font-post-title</code>, <code>--font-article-body</code>,
				<code>--font-ui</code>.
			</p>

			<div class="type-grid">
				<div class="type-block">
					<span class="type-tag">page-title</span>
					<p class="type-display">The morning edition</p>
				</div>
				<div class="type-block">
					<span class="type-tag">post-title</span>
					<p class="type-post">Court narrows scope of landmark privacy ruling</p>
				</div>
				<div class="type-block">
					<span class="type-tag">article-body</span>
					<p class="type-body">
						Reading is the product. Body copy breathes with generous rhythm, keeps a measure
						that never outruns the eye, and never drops below the contrast floor.
					</p>
				</div>
				<div class="type-block">
					<span class="type-tag">ui</span>
					<p class="type-ui">Interface copy stays at 14px, weight 500 for controls.</p>
				</div>
				<div class="type-block">
					<span class="type-tag">mono</span>
					<p class="type-mono">GET /api/version → 200 · 12ms</p>
				</div>
				<div class="type-block">
					<span class="type-tag">kicker</span>
					<p class="ui-kicker">Section label</p>
				</div>
			</div>

			<div class="type-ladder ui-card ui-card--quiet">
				<div class="ladder-row" style="color: var(--color-base-content)">
					<span>base-content</span><em>100% — body copy floor is above this</em>
				</div>
				<div class="ladder-row text-muted">
					<span>text-muted</span><em>74% — meta lines, captions</em>
				</div>
				<div class="ladder-row text-subtle">
					<span>text-subtle</span><em>62% — secondary copy, never below</em>
				</div>
				<div class="ladder-row text-faint">
					<span>text-faint</span><em>48% — decorative separators only</em>
				</div>
			</div>
		</section>

		<!-- ══ 02 Color ══════════════════════════════════════════════════════ -->
		<section id="color" class="section">
			<div class="section-head">
				<span class="section-num">02</span>
				<h2>Color</h2>
			</div>
			<p class="note">
				Neutral canvas, one yellow accent. The cool companion exists for palette depth only —
				never as a second competing accent.
			</p>
			<div class="swatch-grid">
				{#each swatches as s (s.v)}
					<div class="swatch">
						<div class="swatch-chip" style:background={`var(${s.v})`}></div>
						<div class="swatch-name">{s.name}</div>
						<div class="swatch-note">{s.note}</div>
						<div class="swatch-value">{resolved[s.v] ?? ''}</div>
					</div>
				{/each}
			</div>
		</section>

		<!-- ══ 03 Buttons ════════════════════════════════════════════════════ -->
		<section id="buttons" class="section">
			<div class="section-head">
				<span class="section-num">03</span>
				<h2>Buttons</h2>
			</div>
			<p class="note">
				Hover brings the surface to life: border strengthens, the button lifts one pixel,
				shadow deepens to <code>--ui-shadow-2</code>. Borders are structural, not hairline.
			</p>

			<div class="demo-row">
				<Button>Default</Button>
				<Button variant="accent">Accent</Button>
				<Button variant="outline">Outline</Button>
				<Button variant="ghost">Ghost</Button>
				<Button variant="danger">Danger</Button>
				<Button variant="success">Success</Button>
			</div>

			<div class="demo-row">
				<Button size="sm">Small</Button>
				<Button>Medium</Button>
				<Button size="lg">Large</Button>
				<Button disabled>Disabled</Button>
				<Button variant="accent" disabled>Disabled</Button>
			</div>

			<div class="demo-row">
				<Button><Bookmark size={15} /> Save</Button>
				<Button variant="accent"><ArrowUpRight size={15} /> Read</Button>
				<Button variant="outline"><Search size={15} /> Search</Button>
				<Button variant="ghost" ariaLabel="Like"><Heart size={16} /></Button>
				<Button variant="ghost" ariaLabel="Bookmark"><Bookmark size={16} /></Button>
			</div>

			<div class="demo-block">
				<Button block>Block — full width inside its container</Button>
			</div>
		</section>

		<!-- ══ 04 Pills ══════════════════════════════════════════════════════ -->
		<section id="pills" class="section">
			<div class="section-head">
				<span class="section-num">04</span>
				<h2>Pills &amp; chips</h2>
			</div>
			<p class="note">
				Tags, filters, counters. Fully round by default; the chip radius preference can
				unify them with the control vocabulary.
			</p>
			<div class="demo-row">
				<span class="ui-pill">Technology</span>
				<span class="ui-pill ui-pill--accent">Machine learning</span>
				<span class="ui-pill"><Tag size={11} /> privacy</span>
				<span class="ui-pill"><span class="dot" style:background="var(--color-success)"></span> 412 feeds</span>
				<span class="ui-pill">antitrust <b>24</b></span>
				<span class="ui-pill ui-pill--accent"><span class="dot" style:background="var(--color-accent)"></span> Top story</span>
			</div>
			<div class="demo-row">
				<span class="ui-pill ui-pill--accent">All</span>
				<span class="ui-pill">Unread</span>
				<span class="ui-pill">Starred</span>
				<span class="ui-pill">Events</span>
				<span class="ui-pill">Web</span>
			</div>
		</section>

		<!-- ══ 05 Cards ══════════════════════════════════════════════════════ -->
		<section id="cards" class="section">
			<div class="section-head">
				<span class="section-num">05</span>
				<h2>Cards</h2>
			</div>
			<p class="note">
				Boxes are earned: a piece of content is boxed only when it stands on its own. Real
				relief comes from <code>--ui-shadow-2</code>, not heavy elevation.
			</p>
			<div class="card-grid">
				<div class="ui-card card-demo">
					<span class="ui-kicker">ui-card</span>
					<p class="card-title">Default relief</p>
					<p class="card-body">
						Border plus shadow-2. The standard container for standalone content.
					</p>
				</div>
				<div class="ui-card ui-card--quiet card-demo">
					<span class="ui-kicker">ui-card--quiet</span>
					<p class="card-title">Quiet relief</p>
					<p class="card-body">Shadow-1 only, for secondary or dense surfaces.</p>
				</div>
				<div class="ui-card card-demo">
					<span class="ui-kicker">Composed</span>
					<p class="card-title">A card earns its box</p>
					<p class="card-body">
						Kicker, serif title, quiet body, then a hairline and a footer bar of real actions.
					</p>
					<div class="card-footer">
						<Button variant="ghost" size="sm">Later</Button>
						<Button variant="accent" size="sm">Open</Button>
					</div>
				</div>
			</div>

			<div class="stat-row">
				<div class="ui-card ui-card--quiet stat-card">
					<span class="stat-value">312</span>
					<span class="stat-label">Articles / week</span>
				</div>
				<div class="ui-card ui-card--quiet stat-card">
					<span class="stat-value">86%</span>
					<span class="stat-label">Smart-tag coverage</span>
				</div>
				<div class="ui-card ui-card--quiet stat-card">
					<span class="stat-value">7.2h</span>
					<span class="stat-label">Median gap</span>
				</div>
			</div>
		</section>

		<!-- ══ 06 Rows ═══════════════════════════════════════════════════════ -->
		<section id="rows" class="section">
			<div class="section-head">
				<span class="section-num">06</span>
				<h2>Rows</h2>
			</div>
			<p class="note">
				Lists are rows, not boxes. PostCard rhythm: hairline separators, hover tints the row
				inside <code>--ui-hover-radius</code>, no nested containers.
			</p>
			<div class="row-list">
				{#each ['Feeds adopt shared vocabulary for release notes', 'Vector index gains payload filters for publisher rank', "Chat router learns to defer to the user's source pick"] as title, i (i)}
					<div class="row-item">
						<div class="row-main">
							<p class="row-title">{title}</p>
							<p class="row-meta">The Verge · 2h ago · <span class="text-faint">8 min read</span></p>
						</div>
						<div class="row-actions">
							<Button variant="ghost" size="sm" ariaLabel="Like"><Heart size={15} /></Button>
							<Button variant="ghost" size="sm" ariaLabel="Bookmark"><Bookmark size={15} /></Button>
						</div>
					</div>
				{/each}
			</div>
		</section>

		<!-- ══ 07 Forms ══════════════════════════════════════════════════════ -->
		<section id="forms" class="section">
			<div class="section-head">
				<span class="section-num">07</span>
				<h2>Forms</h2>
			</div>
			<p class="note">
				Fields share the control vocabulary: <code>--ui-radius-sm</code>, structural border,
				base-200 wash. Focus is the accent — outline plus ring, nothing subtler.
			</p>
			<div class="form-grid">
				<label class="fgroup">
					<span class="flabel">Text field</span>
					<input class="ui-field" type="text" placeholder="Search articles, feeds, tags…" />
				</label>
				<label class="fgroup">
					<span class="flabel">Select</span>
					<select class="ui-field">
						<option>Refresh every 6 hours</option>
						<option>Refresh every 12 hours</option>
						<option>Refresh daily</option>
					</select>
				</label>
				<label class="fgroup span-2">
					<span class="flabel">Textarea</span>
					<textarea class="ui-field" rows="3" placeholder="Write a note about this feed…"></textarea>
				</label>
				<label class="fgroup">
					<span class="flabel">Disabled</span>
					<input class="ui-field" type="text" value="Not editable" disabled />
				</label>
				<div class="fgroup">
					<span class="flabel">Controls</span>
					<div class="controls-row">
						<label class="check">
							<input type="checkbox" checked style:accent-color="var(--color-accent)" />
							Checkbox
						</label>
						<label class="check">
							<input type="radio" name="demo-radio" checked style:accent-color="var(--color-accent)" />
							Radio A
						</label>
						<label class="check">
							<input type="radio" name="demo-radio" style:accent-color="var(--color-accent)" />
							Radio B
						</label>
						<button
							type="button"
							class="switch"
							aria-pressed={demoSwitch}
							aria-label="Demo switch"
							onclick={() => (demoSwitch = !demoSwitch)}
						></button>
						<input type="range" min="0" max="100" style:accent-color="var(--color-accent)" aria-label="Demo range" />
					</div>
				</div>
				<div class="fgroup">
					<span class="flabel">Segmented</span>
					<div class="seg" role="group" aria-label="Demo segmented">
						{#each ['grid', 'list', 'compact'] as s (s)}
							<button type="button" aria-pressed={demoSeg === s} onclick={() => (demoSeg = s)}>
								{s}
							</button>
						{/each}
					</div>
				</div>
			</div>
		</section>

		<!-- ══ 08 Feedback ═══════════════════════════════════════════════════ -->
		<section id="feedback" class="section">
			<div class="section-head">
				<span class="section-num">08</span>
				<h2>Feedback</h2>
			</div>
			<p class="note">
				Semantic colors mark state; copy stays readable. Badges use the pill vocabulary with
				a semantic dot.
			</p>
			<div class="alert-stack">
				<div class="alert alert--info">
					<Info size={16} color="var(--color-info)" />
					<div>
						<p class="alert-title">Info</p>
						<p class="alert-body">Background refresh is scheduled for 05:00 local time.</p>
					</div>
				</div>
				<div class="alert alert--success">
					<CircleCheck size={16} color="var(--color-success)" />
					<div>
						<p class="alert-title">Success</p>
						<p class="alert-body">Feed repaired — 14 new entries imported.</p>
					</div>
				</div>
				<div class="alert alert--warning">
					<TriangleAlert size={16} color="var(--color-warning)" />
					<div>
						<p class="alert-title">Warning</p>
						<p class="alert-body">Three feeds have failed twice in a row.</p>
					</div>
				</div>
				<div class="alert alert--error">
					<CircleX size={16} color="var(--color-error)" />
					<div>
						<p class="alert-title">Error</p>
						<p class="alert-body">Could not reach the recommendation service.</p>
					</div>
				</div>
			</div>
			<div class="demo-row">
				<span class="ui-pill"><span class="dot" style:background="var(--color-success)"></span> Healthy</span>
				<span class="ui-pill"><span class="dot" style:background="var(--color-warning)"></span> Failing</span>
				<span class="ui-pill"><span class="dot" style:background="var(--color-error)"></span> Dead</span>
				<span class="ui-pill"><span class="dot" style:background="var(--ui-text-faint)"></span> Unknown</span>
			</div>
			<div class="empty">
				<Inbox size={28} color="var(--ui-text-faint)" />
				<p class="empty-title">Nothing here yet</p>
				<p class="empty-body">Your weekly events will appear once feeds are refreshed.</p>
				<Button variant="outline" size="sm"><Rss size={14} /> Browse feeds</Button>
			</div>
		</section>

		<!-- ══ 09 Relief ═════════════════════════════════════════════════════ -->
		<section id="relief" class="section">
			<div class="section-head">
				<span class="section-num">09</span>
				<h2>Relief &amp; radius</h2>
			</div>
			<p class="note">
				Relief, not flatness — but short radius, low spread. The lab bar drives everything
				live: <b>Fill</b> (Gray/Soft/White/Login/Flat) and <b>Opacity</b> repaint the field
				and control surfaces, <b>Border</b> sets the structural border tone, <b>Shadow</b>
				scales the near/far shadow layers. <b>Login</b> is the exact login-screen recipe
				(base-200 @ 50%); pair it with Border ≈ 30% to complete the look. Also try White +
				Opacity 100 + Shadow ×1.5 for the flat modern one.
			</p>
			<div class="relief-grid">
				<div class="relief-tile" style:box-shadow="var(--ui-shadow-1)">shadow-1</div>
				<div class="relief-tile" style:box-shadow="var(--ui-shadow-2)">shadow-2</div>
				<div class="relief-tile" style:box-shadow="var(--ui-shadow-3)">shadow-3</div>
				<div class="relief-tile relief-gloss">gloss + fill</div>
			</div>
			<div class="radius-grid">
				{#each [['xs', '--ui-radius-xs'], ['sm', '--ui-radius-sm'], ['md', '--ui-radius'], ['lg', '--ui-radius-lg'], ['xl', '--ui-radius-xl'], ['full', '--ui-radius-full']] as [label, token] (label)}
					<div class="radius-tile" style:border-radius={`var(${token})`}>
						{label}
					</div>
				{/each}
			</div>
		</section>

		<!-- ══ 10 Glass ══════════════════════════════════════════════════════ -->
		<section id="glass" class="section">
			<div class="section-head">
				<span class="section-num">10</span>
				<h2>Glass chrome</h2>
			</div>
			<p class="note">
				Frozen glass belongs to chrome — nav bars, top bars, overlays — never to cards or
				reading surfaces. Toggle it in the lab bar to compare.
			</p>
			<div class="glass-stage">
				<div class="blob blob--a"></div>
				<div class="blob blob--b"></div>
				<div class="glass-panel">
					<span class="ui-kicker">glass-bg-strong</span>
					<p>Frosted surface with backdrop blur and a soft border.</p>
				</div>
				<div class="glass-bar">
					<span class="glass-bar-dot"></span>
					<span class="glass-bar-label">Toolbar on glass-bg</span>
					<Button variant="ghost" size="sm">Action</Button>
				</div>
			</div>
		</section>

		<!-- ══ 11 Motion ═════════════════════════════════════════════════════ -->
		<section id="motion" class="section">
			<div class="section-head">
				<span class="section-num">11</span>
				<h2>Motion</h2>
			</div>
			<p class="note">
				Fluid and concise: one shared decelerating curve (<code>--ui-ease</code>), three
				durations. Hover the row to see each duration respond.
			</p>
			<div class="motion-row">
				<div class="motion-tile" style:transition-duration="var(--ui-dur-1)">dur-1 · 120ms</div>
				<div class="motion-tile" style:transition-duration="var(--ui-dur-2)">dur-2 · 180ms</div>
				<div class="motion-tile" style:transition-duration="var(--ui-dur-3)">dur-3 · 280ms</div>
			</div>
		</section>

		<!-- ══ 13 Home filter bar ═══════════════════════════════════════════ -->
		<section id="filterbar" class="section">
			<div class="section-head">
				<span class="section-num">13</span>
				<h2>Home filter bar</h2>
			</div>
			<p class="note">
				Faithful replica of the HomeTab filter bar — same class names
				(<code>.mode-pill</code>, <code>.filter-chip</code>), so attribute options like
				<code>data-border</code> and <code>data-chip-icons</code> behave exactly as in the
				app. One chip shows an applied filter with its clear badge.
			</p>
			<div class="fb-stage">
				<div class="filter-bar">
					<div class="mode-pill" role="group" aria-label="Feed mode">
						<button type="button" class="mode-btn active" aria-pressed="true">
							<span>For you</span>
						</button>
						<button type="button" class="mode-btn" aria-pressed="false">
							<span>Recent</span>
						</button>
						<button type="button" class="mode-btn" aria-pressed="false">
							<span>Saved</span>
						</button>
					</div>
					<div class="picker-wrap">
						<button type="button" class="filter-chip">
							<FolderOpen size={13} strokeWidth={2} />
							<span class="chip-label">Folder</span>
							<span class="chevron-wrap"><ChevronDown size={11} /></span>
						</button>
					</div>
					<div class="picker-wrap">
						<button type="button" class="filter-chip chip-active">
							<Rss size={13} strokeWidth={2} />
							<span class="chip-label">Ars Technica</span>
							<span class="chip-clear"><X size={10} /></span>
						</button>
					</div>
					<div class="picker-wrap">
						<button type="button" class="filter-chip">
							<Tag size={13} strokeWidth={2} />
							<span class="chip-label">Tag</span>
							<span class="chevron-wrap"><ChevronDown size={11} /></span>
						</button>
					</div>
				</div>
			</div>
		</section>

		<!-- ══ 14 Post cards & covers ════════════════════════════════════════ -->
		<section id="covers" class="section">
			<div class="section-head">
				<span class="section-num">14</span>
				<h2>Post cards &amp; covers</h2>
			</div>
			<p class="note">
				The PostCard rhythm with its three cover arrangements: right thumbnail
				(<code>.cover-image--right</code>), bottom banner (<code>.cover-image--bottom</code>)
				and text-only. On real articles <code>data-cover-fit</code> switches the image
				between <code>fill</code> and <code>proportions</code>.
			</p>
			<div class="pc-grid">
				<!-- Right thumbnail -->
				<article class="post-card">
					<div class="post-content">
						<header class="publisher-row">
							<span class="feed-icon feed-icon--ph"><Rss size={9} /></span>
							<span class="feed-link"><span class="feed-title">Ars Technica</span></span>
							<span class="separator" aria-hidden="true">·</span>
							<span class="author">Ashley Belanger</span>
							<span class="pub-date">2h</span>
						</header>
						<p class="title-link">Judges weigh algorithmic feeds in landmark platform case</p>
						<p class="description">
							A ruling expected early next year would decide how much control platforms
							have over ranking systems — and whether users can demand a chronological
							option by default.
						</p>
						<div class="tag-chips">
							<span class="tag-chip" style:--chip-color="var(--ui-accent-secondary)">regulation</span>
							<span class="tag-chip tag-chip--auto" style:--chip-color="var(--color-info)">courts</span>
						</div>
						<footer class="actions-row">
							<button type="button" class="action-btn action-active" aria-label="Liked">
								<Heart size={15} fill="currentColor" />
							</button>
							<button type="button" class="action-btn" aria-label="Dislike">
								<ThumbsDown size={15} />
							</button>
							<span class="score-pill score-pill-high">0.87</span>
							<button type="button" class="action-btn" aria-label="Tag"><Tag size={15} /></button>
							<button type="button" class="action-btn" aria-label="Save"><Bookmark size={15} /></button>
						</footer>
					</div>
					<div class="cover-image cover-image--right cover-ph" aria-hidden="true"></div>
				</article>

				<!-- Bottom banner -->
				<article class="post-card">
					<div class="post-content">
						<header class="publisher-row">
							<span class="feed-icon feed-icon--ph"><Rss size={9} /></span>
							<span class="feed-link"><span class="feed-title">The Verge</span></span>
							<span class="separator" aria-hidden="true">·</span>
							<span class="author">Nilay Patel</span>
							<span class="pub-date">4h</span>
						</header>
						<p class="title-link">The vector index gains payload filters for publisher rank</p>
						<p class="description">
							Feed health columns join the search index, so ranking can finally tell a
							silent feed from a dead one without a separate health call.
						</p>
						<div class="cover-image cover-image--bottom cover-ph" aria-hidden="true"></div>
						<footer class="actions-row">
							<button type="button" class="action-btn" aria-label="Like"><Heart size={15} /></button>
							<button type="button" class="action-btn" aria-label="Dislike"><ThumbsDown size={15} /></button>
							<span class="score-pill">0.42</span>
							<button type="button" class="action-btn" aria-label="Tag"><Tag size={15} /></button>
							<button type="button" class="action-btn" aria-label="Save"><Bookmark size={15} /></button>
						</footer>
					</div>
				</article>

				<!-- Text only -->
				<article class="post-card">
					<div class="post-content">
						<header class="publisher-row">
							<span class="feed-icon feed-icon--ph"><Rss size={9} /></span>
							<span class="feed-link"><span class="feed-title">Hacker News</span></span>
							<span class="pub-date">6h</span>
						</header>
						<p class="title-link">Show HN: a static design-system panorama for a RSS reader</p>
						<p class="description">
							Every primitive, tone and relief of the application collected in one
							horizontal band, driven by the same appearance stores as the real UI.
						</p>
						<div class="tag-chips">
							<span class="tag-chip tag-chip--auto" style:--chip-color="var(--color-success)">design</span>
						</div>
						<footer class="actions-row">
							<button type="button" class="action-btn" aria-label="Like"><Heart size={15} /></button>
							<button type="button" class="action-btn" aria-label="Dislike"><ThumbsDown size={15} /></button>
							<span class="score-pill score-pill-mid">0.55</span>
							<button type="button" class="action-btn" aria-label="Tag"><Tag size={15} /></button>
							<button type="button" class="action-btn" aria-label="Save"><Bookmark size={15} /></button>
						</footer>
					</div>
				</article>
			</div>
		</section>

		<!-- ══ 15 Followers list ═════════════════════════════════════════════ -->
		<section id="followers" class="section">
			<div class="section-head">
				<span class="section-num">15</span>
				<h2>Followers list</h2>
			</div>
			<p class="note">
				The FollowersTab hierarchy: folder row with count badge, feed rows with drag
				handle, favicon (with fallback), unread/error badges and the hover-only menu —
				plus the real empty state.
			</p>
			<div class="fol-stage">
				<div class="folder-block">
					<div class="folder-row">
						<button type="button" class="chevron-btn" aria-label="Collapse folder">
							<ChevronDown size={14} strokeWidth={2} />
						</button>
						<span class="folder-name">Technology</span>
						<span class="folder-badge">3</span>
						<button type="button" class="more-btn" aria-label="Folder menu">
							<MoreHorizontal size={14} strokeWidth={2} />
						</button>
					</div>
					<ul class="feed-list">
						<li class="feed-row">
							<span class="drag-handle"><GripVertical size={14} strokeWidth={2} /></span>
							<span class="feed-favicon-fallback"><Rss size={10} /></span>
							<span class="feed-label">Ars Technica</span>
							<span class="unread-badge">12</span>
							<button type="button" class="more-btn" aria-label="Feed menu">
								<MoreHorizontal size={14} strokeWidth={2} />
							</button>
						</li>
						<li class="feed-row">
							<span class="drag-handle"><GripVertical size={14} strokeWidth={2} /></span>
							<span class="feed-favicon-fallback"><Rss size={10} /></span>
							<span class="feed-label">The Verge</span>
							<button type="button" class="feed-error-badge" aria-label="Feed failing">
								<TriangleAlert size={14} strokeWidth={2} />
							</button>
							<button type="button" class="more-btn" aria-label="Feed menu">
								<MoreHorizontal size={14} strokeWidth={2} />
							</button>
						</li>
						<li class="feed-row">
							<span class="drag-handle"><GripVertical size={14} strokeWidth={2} /></span>
							<span class="feed-favicon-fallback"><Rss size={10} /></span>
							<span class="feed-label">Hacker News</span>
							<button type="button" class="more-btn" aria-label="Feed menu">
								<MoreHorizontal size={14} strokeWidth={2} />
							</button>
						</li>
					</ul>
				</div>
				<div class="state-center fol-empty">
					<span class="empty-icon"><Rss size={34} strokeWidth={1.5} /></span>
					<p class="state-empty">You don't follow any feeds yet.</p>
					<button type="button" class="empty-cta"><Plus size={14} /> Add first feed</button>
				</div>
			</div>
		</section>

		<!-- ══ 16 Search tab ═════════════════════════════════════════════════ -->
		<section id="search" class="section">
			<div class="section-head">
				<span class="section-num">16</span>
				<h2>Search tab</h2>
			</div>
			<p class="note">
				The search screen anatomy: wide field with accent focus ring, results meta,
				sub-row results with fallback monograms, and the web-search divider.
			</p>
			<div class="search-replica">
				<div class="search-row">
					<div class="search-form">
						<div class="search-wrap">
							<Search size={16} strokeWidth={2} />
							<span class="search-input">platform regulation</span>
						</div>
					</div>
				</div>
				<div class="tab-bar">
					<div class="mode-pill" role="group" aria-label="Search scope">
						<button type="button" class="mode-btn active" aria-pressed="true">
							<span>Feeds</span>
						</button>
						<button type="button" class="mode-btn" aria-pressed="false">
							<span>Web</span>
						</button>
					</div>
					<span class="results-meta">
						<span class="query-label">"platform regulation"</span> · 24 results · 18 ms
					</span>
				</div>
				<div class="results-wrap">
					<p class="section-label">Your feeds</p>
					<a class="sub-row" href="#search" onclick={(e) => e.preventDefault()}>
						<span class="sub-fallback">AT</span>
						<span class="sub-info">
							<span class="sub-title">Judges weigh algorithmic feeds in a case that could reshape platform law</span>
							<span class="sub-url">arstechnica.com › tech-policy › 2026 › 12</span>
						</span>
					</a>
					<a class="sub-row" href="#search" onclick={(e) => e.preventDefault()}>
						<span class="sub-fallback">VN</span>
						<span class="sub-info">
							<span class="sub-title">The court session that put ranking algorithms on trial</span>
							<span class="sub-url">theverge.com › courts › algorithmic-feeds</span>
						</span>
					</a>
					<a class="sub-row" href="#search" onclick={(e) => e.preventDefault()}>
						<span class="sub-fallback">HN</span>
						<span class="sub-info">
							<span class="sub-title">Ask HN: should chronological order be a legal requirement?</span>
							<span class="sub-url">news.ycombinator.com › item › 41228831</span>
						</span>
					</a>
					<div class="online-divider">
						<span class="divider-line"></span>
						<button type="button" class="btn-search-online">Search the web</button>
						<span class="divider-line"></span>
					</div>
				</div>
			</div>
		</section>

		<!-- ══ 17 Composite ══════════════════════════════════════════════════ -->
		<section id="composite" class="section">
			<div class="section-head">
				<span class="section-num">17</span>
				<h2>Composite</h2>
			</div>
			<p class="note">
				Everything at once: hierarchy, serif titles, pills, hairline, actions — one
				horizontal band shows the whole language in context.
			</p>
			<div class="ui-card composite">
				<div class="composite-head">
					<span class="ui-kicker">Today · December 22</span>
					<div class="demo-row-inline">
						<span class="ui-pill ui-pill--accent">12 new</span>
						<span class="ui-pill">Science</span>
					</div>
				</div>
				<p class="composite-title">
					Judges weigh algorithmic feeds in a case that could reshape platform law
				</p>
				<p class="composite-body">
					A ruling expected early next year would decide how much control platforms have
					over ranking systems — and whether users can demand a chronological option by
					default. Reporters inside the courtroom describe a bench split on liability.
				</p>
				<div class="demo-row-inline">
					<span class="ui-pill">regulation</span>
					<span class="ui-pill">platforms</span>
					<span class="ui-pill">courts</span>
				</div>
				<hr class="ui-divider" />
				<div class="composite-foot">
					<span class="composite-meta">Ars Technica · 42 min · <span class="text-faint">6 min read</span></span>
					<div class="composite-actions">
						<Button variant="ghost" size="sm" ariaLabel="Like"><Heart size={15} /></Button>
						<Button variant="ghost" size="sm" ariaLabel="Bookmark"><Bookmark size={15} /></Button>
						<Button variant="accent" size="sm">Read article <ArrowUpRight size={14} /></Button>
					</div>
				</div>
			</div>
		</section>

		<footer class="foot">
			<hr class="ui-divider" />
			<p class="text-subtle">
				Berga design system — static panorama. Tokens live in <code>app.css</code>; every
				control above writes to the real appearance stores.
			</p>
		</footer>
	</div>
</div>

<style>
	.sheet {
		min-height: 100dvh;
		background: var(--color-base-100);
		color: var(--color-base-content);
		font-family: var(--font-ui);
	}

	/* ── Lab bar ─────────────────────────────────────────────────────────── */
	.lab-bar {
		position: sticky;
		top: 0;
		z-index: 50;
		background: var(--glass-bg);
		backdrop-filter: var(--glass-blur);
		-webkit-backdrop-filter: var(--glass-blur);
		border-bottom: 1px solid var(--glass-border);
	}

	.lab-bar-inner {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 0.75rem 1.5rem;
		max-width: 76rem;
		margin: 0 auto;
		padding: 0.6rem 1.5rem;
	}

	.lab-group {
		display: flex;
		align-items: center;
		gap: 0.5rem;
	}

	.lab-label {
		font-size: 0.6875rem;
		font-weight: 600;
		letter-spacing: 0.09em;
		text-transform: uppercase;
		color: var(--ui-text-subtle);
	}

	.lab-range {
		width: 4rem;
		accent-color: var(--color-accent);
	}

	.lab-slider {
		display: inline-flex;
		align-items: center;
		gap: 0.35rem;
		font-size: 0.6875rem;
		color: var(--ui-text-muted);
	}

	.lab-slider input {
		width: 5rem;
		accent-color: var(--color-accent);
	}

	.lab-color {
		width: 1.6rem;
		height: 1.6rem;
		padding: 0;
		border: var(--ui-border-width) solid var(--ui-border-color);
		border-radius: var(--ui-radius-xs);
		background: none;
		cursor: pointer;
	}

	.lab-reset {
		border: 0;
		background: none;
		color: var(--ui-text-subtle);
		font: inherit;
		font-size: 0.75rem;
		cursor: pointer;
	}

	.lab-reset:hover {
		color: var(--ui-text);
	}

	.lab-select {
		min-height: 2rem;
		padding: 0.2rem 0.4rem;
		border: var(--ui-border-width) solid var(--ui-border-color);
		border-radius: var(--ui-radius-xs);
		background: color-mix(in oklch, var(--color-base-200) 72%, transparent);
		color: var(--color-base-content);
		font-family: var(--font-ui);
		font-size: 0.75rem;
		cursor: pointer;
	}

	.lab-warn {
		border-color: var(--color-accent-line);
		color: var(--color-accent);
		background: var(--color-accent-soft);
	}

	/* Segmented control */
	.seg {
		display: inline-flex;
		gap: 2px;
		padding: 2px;
		border: var(--ui-border-width) solid var(--ui-border-color);
		border-radius: var(--ui-radius-sm);
		background: color-mix(in oklch, var(--color-base-200) 72%, transparent);
	}

	.seg button {
		border: 0;
		background: transparent;
		color: var(--ui-text-muted);
		font: inherit;
		font-size: 0.8125rem;
		font-weight: var(--ui-control-weight);
		padding: 0.3rem 0.7rem;
		border-radius: calc(var(--ui-radius-sm) - 2px);
		cursor: pointer;
		transition:
			color var(--ui-dur-2) var(--ui-ease),
			background-color var(--ui-dur-2) var(--ui-ease);
	}

	.seg button:hover {
		color: var(--ui-text);
	}

	.seg button[aria-pressed='true'] {
		background: var(--color-base-100);
		color: var(--color-base-content);
		border: var(--ui-border-width) solid var(--ui-border-color);
		box-shadow: var(--ui-shadow-1);
	}

	/* Switch */
	.switch {
		position: relative;
		flex: none;
		width: 2.4rem;
		height: 1.35rem;
		border-radius: var(--ui-radius-full);
		border: var(--ui-border-width) solid var(--ui-border-color);
		background: color-mix(in oklch, var(--color-base-200) 72%, transparent);
		cursor: pointer;
		transition:
			background var(--ui-dur-2) var(--ui-ease),
			border-color var(--ui-dur-2) var(--ui-ease);
	}

	.switch::after {
		content: '';
		position: absolute;
		top: 50%;
		left: 0.18rem;
		translate: 0 -50%;
		width: 0.9rem;
		height: 0.9rem;
		border-radius: 50%;
		background: var(--color-base-content);
		opacity: 0.7;
		transition:
			translate var(--ui-dur-2) var(--ui-ease),
			background var(--ui-dur-2) var(--ui-ease),
			opacity var(--ui-dur-2) var(--ui-ease);
	}

	.switch[aria-pressed='true'] {
		background: var(--color-accent);
		border-color: color-mix(in oklch, var(--color-accent) 62%, var(--color-base-content) 16%);
	}

	.switch[aria-pressed='true']::after {
		translate: 1rem -50%;
		background: var(--color-accent-content);
		opacity: 1;
	}

	/* ── Layout shell ────────────────────────────────────────────────────── */
	.content {
		max-width: 76rem;
		margin: 0 auto;
		padding: 0 1.5rem 4rem;
	}

	.hero {
		padding: 4rem 0 1rem;
		max-width: 50rem;
	}

	.hero-title {
		font-family: var(--font-page-title);
		font-size: clamp(2.75rem, 7vw, 4.5rem);
		font-weight: 500;
		line-height: 1.02;
		letter-spacing: var(--ui-title-tracking);
		margin: 0.5rem 0 1rem;
	}

	.hero-sub {
		font-family: var(--font-article-body);
		font-size: 1.125rem;
		line-height: 1.7;
		color: var(--ui-text-muted);
		max-width: 42rem;
	}

	.hero-pills {
		display: flex;
		flex-wrap: wrap;
		gap: 0.4rem;
		margin-top: 1.5rem;
	}

	.toc {
		display: flex;
		flex-wrap: wrap;
		gap: 0.4rem;
		margin-top: 1.25rem;
	}

	.hero-note {
		font-size: 0.75rem;
		margin: 0.9rem 0 0;
	}

	.toc-chip {
		text-decoration: none;
	}

	/* ── Sections ────────────────────────────────────────────────────────── */
	.section {
		margin-top: 4.5rem;
		scroll-margin-top: 6rem;
	}

	.section-head {
		display: flex;
		align-items: baseline;
		gap: 0.75rem;
		margin-bottom: 0.75rem;
	}

	.section-num {
		font-family: var(--font-mono);
		font-size: 0.75rem;
		color: var(--ui-text-faint);
	}

	h2 {
		font-family: var(--font-page-title);
		font-size: 1.75rem;
		font-weight: 500;
		letter-spacing: var(--ui-title-tracking);
		margin: 0;
	}

	.note {
		font-size: 0.875rem;
		line-height: 1.6;
		color: var(--ui-text-subtle);
		max-width: 46rem;
		margin: 0 0 1.5rem;
	}

	.note code {
		font-family: var(--font-mono);
		font-size: 0.75rem;
		color: var(--ui-text-muted);
	}

	.demo-row {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 0.6rem;
		margin-bottom: 1rem;
	}

	.demo-row-inline {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 0.4rem;
	}

	.dot {
		width: 0.4rem;
		height: 0.4rem;
		border-radius: 50%;
		background: var(--color-base-content);
	}

	.demo-block {
		max-width: 28rem;
	}

	/* ── Typography specimen ─────────────────────────────────────────────── */
	.type-grid {
		display: grid;
		grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
		gap: 1.5rem 2.5rem;
		margin-bottom: 2rem;
	}

	.type-block {
		min-width: 0;
	}

	.type-tag {
		display: block;
		font-family: var(--font-mono);
		font-size: 0.6875rem;
		color: var(--ui-text-faint);
		margin-bottom: 0.4rem;
	}

	.type-display {
		font-family: var(--font-page-title);
		font-size: 2.25rem;
		font-weight: 500;
		line-height: 1.1;
		letter-spacing: var(--ui-title-tracking);
		margin: 0;
	}

	.type-post {
		font-family: var(--font-post-title);
		font-size: 1.375rem;
		font-weight: 500;
		line-height: 1.25;
		letter-spacing: var(--ui-title-tracking);
		margin: 0;
	}

	.type-body {
		font-family: var(--font-article-body);
		font-size: 1.0625rem;
		line-height: var(--article-line-height);
		margin: 0;
	}

	.type-ui {
		font-family: var(--font-ui);
		font-size: 0.875rem;
		margin: 0;
	}

	.type-mono {
		font-family: var(--font-mono);
		font-size: 0.8125rem;
		color: var(--ui-text-muted);
		margin: 0;
	}

	.type-ladder {
		padding: 1.25rem 1.5rem;
	}

	.ladder-row {
		display: flex;
		flex-wrap: wrap;
		align-items: baseline;
		justify-content: space-between;
		gap: 0.5rem 1.5rem;
		padding: 0.5rem 0;
	}

	.ladder-row + .ladder-row {
		border-top: 1px solid var(--ui-hairline);
	}

	.ladder-row span {
		font-weight: 600;
		font-size: 0.875rem;
	}

	.ladder-row em {
		font-style: normal;
		font-size: 0.8125rem;
	}

	/* ── Color ───────────────────────────────────────────────────────────── */
	.swatch-grid {
		display: grid;
		grid-template-columns: repeat(auto-fill, minmax(150px, 1fr));
		gap: 1rem;
	}

	.swatch-chip {
		height: 4.5rem;
		border: var(--ui-border-width) solid var(--ui-hairline);
		border-radius: var(--ui-radius-sm);
	}

	.swatch-name {
		font-size: 0.75rem;
		font-weight: 600;
		margin-top: 0.5rem;
	}

	.swatch-note {
		font-size: 0.6875rem;
		color: var(--ui-text-subtle);
	}

	.swatch-value {
		font-family: var(--font-mono);
		font-size: 0.625rem;
		color: var(--ui-text-faint);
		word-break: break-all;
	}

	/* ── Cards ───────────────────────────────────────────────────────────── */
	.card-grid {
		display: grid;
		grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
		gap: 1.25rem;
		margin-bottom: 1.25rem;
	}

	.card-demo {
		padding: 1.25rem 1.5rem;
	}

	.card-title {
		font-family: var(--font-post-title);
		font-size: 1.125rem;
		font-weight: 500;
		margin: 0.5rem 0 0.4rem;
	}

	.card-body {
		font-size: 0.875rem;
		line-height: 1.55;
		color: var(--ui-text-muted);
		margin: 0;
	}

	.card-footer {
		display: flex;
		justify-content: flex-end;
		gap: 0.5rem;
		margin-top: 1rem;
		padding-top: 1rem;
		border-top: 1px solid var(--ui-hairline);
	}

	.stat-row {
		display: grid;
		grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
		gap: 1rem;
	}

	.stat-card {
		padding: 1rem 1.25rem;
	}

	.stat-value {
		display: block;
		font-family: var(--font-page-title);
		font-size: 1.75rem;
		font-weight: 500;
		letter-spacing: var(--ui-title-tracking);
	}

	.stat-label {
		display: block;
		font-size: 0.75rem;
		color: var(--ui-text-subtle);
		margin-top: 0.15rem;
	}

	/* ── Rows ────────────────────────────────────────────────────────────── */
	.row-list {
		border-top: 1px solid var(--ui-hairline);
	}

	.row-item {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 1rem;
		padding: 0.9rem 0.75rem;
		border-bottom: 1px solid var(--ui-hairline);
		border-radius: var(--ui-hover-radius, var(--ui-radius-lg));
		transition: background-color var(--ui-dur-2) var(--ui-ease);
	}

	.row-item:hover {
		background: color-mix(in oklch, var(--color-base-content) 4%, transparent);
	}

	.row-main {
		min-width: 0;
	}

	.row-title {
		font-family: var(--font-post-title);
		font-size: 1rem;
		font-weight: var(--postcard-title-weight, 500);
		line-height: 1.35;
		margin: 0;
	}

	.row-meta {
		font-size: 0.75rem;
		color: var(--ui-text-subtle);
		margin: 0.25rem 0 0;
	}

	.row-actions {
		display: flex;
		flex: none;
		gap: 0.25rem;
		opacity: 0;
		transition: opacity var(--ui-dur-2) var(--ui-ease);
	}

	.row-item:hover .row-actions,
	.row-item:focus-within .row-actions {
		opacity: 1;
	}

	/* ── Forms ───────────────────────────────────────────────────────────── */
	.form-grid {
		display: grid;
		grid-template-columns: 1fr 1fr;
		gap: 1.25rem 1.5rem;
	}

	.span-2 {
		grid-column: span 2;
	}

	.fgroup {
		display: block;
		min-width: 0;
	}

	.flabel {
		display: block;
		font-size: 0.8125rem;
		color: var(--ui-text-muted);
		margin-bottom: 0.4rem;
	}

	.ui-field:disabled {
		opacity: 0.55;
		cursor: not-allowed;
	}

	textarea.ui-field {
		resize: vertical;
	}

	.controls-row {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 1rem;
		padding: 0.35rem 0;
	}

	.check {
		display: inline-flex;
		align-items: center;
		gap: 0.4rem;
		font-size: 0.8125rem;
		color: var(--ui-text-muted);
		cursor: pointer;
	}

	.check input {
		width: 1rem;
		height: 1rem;
		cursor: pointer;
	}

	@media (max-width: 640px) {
		.form-grid {
			grid-template-columns: 1fr;
		}

		.span-2 {
			grid-column: auto;
		}
	}

	/* ── Feedback ────────────────────────────────────────────────────────── */
	.alert-stack {
		display: grid;
		gap: 0.75rem;
		max-width: 40rem;
		margin-bottom: 1.25rem;
	}

	.alert {
		display: flex;
		gap: 0.75rem;
		padding: 0.875rem 1rem;
		border: var(--ui-border-width) solid var(--ui-hairline);
		border-left-width: 3px;
		border-radius: var(--ui-radius);
		background: color-mix(in oklch, var(--color-base-200) 55%, transparent);
	}

	.alert :global(svg) {
		flex: none;
		margin-top: 0.1rem;
	}

	.alert-title {
		font-size: 0.8125rem;
		font-weight: 600;
		margin: 0;
	}

	.alert-body {
		font-size: 0.8125rem;
		color: var(--ui-text-muted);
		margin: 0.15rem 0 0;
	}

	.alert--info {
		border-left-color: var(--color-info);
	}

	.alert--info .alert-title {
		color: var(--color-info);
	}

	.alert--success {
		border-left-color: var(--color-success);
	}

	.alert--success .alert-title {
		color: var(--color-success);
	}

	.alert--warning {
		border-left-color: var(--color-warning);
	}

	.alert--warning .alert-title {
		color: var(--color-warning);
	}

	.alert--error {
		border-left-color: var(--color-error);
	}

	.alert--error .alert-title {
		color: var(--color-error);
	}

	.empty {
		display: grid;
		place-items: center;
		gap: 0.35rem;
		padding: 3rem 1rem;
		border: 1.5px dashed var(--ui-border-color);
		border-radius: var(--ui-radius-lg);
		text-align: center;
		max-width: 40rem;
	}

	.empty-title {
		font-family: var(--font-post-title);
		font-size: 1rem;
		font-weight: 500;
		margin: 0.35rem 0 0;
	}

	.empty-body {
		font-size: 0.8125rem;
		color: var(--ui-text-subtle);
		margin: 0 0 0.75rem;
	}

	/* ── Relief & radius ─────────────────────────────────────────────────── */
	.relief-grid {
		display: grid;
		grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
		gap: 1.25rem;
		margin-bottom: 1.5rem;
	}

	.relief-tile {
		display: grid;
		place-items: center;
		height: 7rem;
		background: var(--color-base-100);
		border: var(--ui-border-width) solid var(--ui-border-color);
		border-radius: var(--ui-radius-lg);
		font-family: var(--font-mono);
		font-size: 0.75rem;
		color: var(--ui-text-muted);
	}

	.relief-gloss {
		background: var(--ui-gloss), var(--ui-control-fill);
	}

	.radius-grid {
		display: grid;
		grid-template-columns: repeat(auto-fit, minmax(110px, 1fr));
		gap: 1rem;
	}

	.radius-tile {
		display: grid;
		place-items: center;
		height: 5rem;
		background: var(--color-base-200);
		border: var(--ui-border-width) solid var(--ui-border-color);
		font-family: var(--font-mono);
		font-size: 0.75rem;
		color: var(--ui-text-muted);
	}

	/* ── Glass ───────────────────────────────────────────────────────────── */
	.glass-stage {
		position: relative;
		height: 300px;
		overflow: hidden;
		border-radius: var(--ui-radius-lg);
		background: var(--color-base-100);
	}

	.blob {
		position: absolute;
		width: 320px;
		height: 320px;
		border-radius: 50%;
		filter: blur(48px);
		opacity: 0.55;
	}

	.blob--a {
		background: var(--color-accent);
		top: -80px;
		left: 8%;
	}

	.blob--b {
		background: var(--ui-accent-secondary);
		bottom: -100px;
		right: 10%;
	}

	.glass-panel {
		position: absolute;
		top: 2.5rem;
		left: 2rem;
		max-width: 22rem;
		padding: 1.25rem 1.5rem;
		border: 1px solid var(--glass-border);
		border-radius: var(--ui-radius-lg);
		background: var(--glass-bg-strong);
		backdrop-filter: var(--glass-blur);
		-webkit-backdrop-filter: var(--glass-blur);
		box-shadow: var(--ui-shadow-3);
	}

	.glass-panel p {
		font-size: 0.875rem;
		color: var(--ui-text-muted);
		margin: 0.4rem 0 0;
	}

	.glass-bar {
		position: absolute;
		right: 2rem;
		bottom: 2rem;
		display: flex;
		align-items: center;
		gap: 0.6rem;
		padding: 0.5rem 0.75rem;
		border: 1px solid var(--glass-border);
		border-radius: var(--ui-radius);
		background: var(--glass-bg);
		backdrop-filter: var(--glass-blur);
		-webkit-backdrop-filter: var(--glass-blur);
	}

	.glass-bar-dot {
		width: 0.5rem;
		height: 0.5rem;
		border-radius: 50%;
		background: var(--color-accent);
	}

	.glass-bar-label {
		font-size: 0.8125rem;
		color: var(--ui-text-muted);
	}

	/* ── Motion ──────────────────────────────────────────────────────────── */
	.motion-row {
		display: grid;
		grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
		gap: 1rem;
	}

	.motion-tile {
		display: grid;
		place-items: center;
		height: 6rem;
		background: var(--color-base-100);
		border: var(--ui-border-width) solid var(--ui-border-color);
		border-radius: var(--ui-radius-lg);
		box-shadow: var(--ui-shadow-1);
		font-family: var(--font-mono);
		font-size: 0.75rem;
		color: var(--ui-text-muted);
		transition:
			transform var(--ui-dur-2) var(--ui-ease),
			box-shadow var(--ui-dur-2) var(--ui-ease),
			border-color var(--ui-dur-2) var(--ui-ease);
	}

	.motion-row:hover .motion-tile {
		transform: translateX(10px) rotate(-1.5deg);
		border-color: var(--ui-border-strong);
		box-shadow: var(--ui-shadow-2);
	}

	/* ── 13 Home filter bar replica (class names copied from HomeFilterBar
	      so global attribute rules like [data-border="on"] .filter-chip
	      and [data-chip-icons="off"] behave exactly as in the app) ────── */
	.fb-stage {
		border: 1px solid var(--ui-hairline);
		border-radius: var(--ui-radius);
		overflow: hidden;
	}

	.filter-bar {
		display: flex;
		align-items: center;
		gap: 8px;
		padding: 10px 12px;
		overflow-x: auto;
		scrollbar-width: none;
	}

	.filter-bar::-webkit-scrollbar {
		display: none;
	}

	.mode-pill {
		display: flex;
		border: var(--ui-border-width, 1px) solid var(--btn-border-color, var(--ui-border-color));
		border-radius: var(--ui-radius-chip, var(--ui-radius-sm));
		padding: 0;
		gap: 0;
		flex-shrink: 0;
		background: var(--btn-fill, transparent);
		overflow: hidden;
	}

	.mode-btn {
		display: flex;
		align-items: center;
		gap: 5px;
		padding: 7px 14px;
		border-radius: 0;
		border: none;
		background: transparent;
		font-family: var(--font-ui);
		font-size: 13px;
		font-weight: 500;
		color: var(--ui-text-muted);
		cursor: pointer;
		transition: background 150ms ease, color 150ms ease, box-shadow 150ms ease;
		white-space: nowrap;
	}

	.mode-btn:hover {
		color: var(--color-base-content);
	}

	.mode-btn.active {
		background: color-mix(in oklch, var(--color-accent) 16%, transparent);
		color: var(--color-accent);
		font-weight: 700;
		box-shadow: inset 0 1px 0 color-mix(in oklch, white 22%, transparent);
	}

	.picker-wrap {
		position: relative;
		flex-shrink: 0;
	}

	.filter-chip {
		display: flex;
		align-items: center;
		gap: 5px;
		padding: 6px 12px;
		border-radius: var(--ui-radius-chip, var(--ui-radius-sm));
		border: var(--ui-border-width, 1px) solid var(--btn-border-color, var(--ui-border-color));
		background: var(--btn-fill, transparent);
		font-family: var(--font-ui);
		font-size: 13px;
		font-weight: 500;
		color: var(--ui-text-muted);
		cursor: pointer;
		transition: background 130ms, color 130ms, border-color 130ms;
		white-space: nowrap;
		max-width: 140px;
	}

	.filter-chip:hover {
		background: var(--color-base-200);
		color: var(--color-base-content);
		border-color: var(--btn-border-strong, var(--ui-border-strong));
	}

	.filter-chip.chip-active {
		background: transparent;
		border-color: color-mix(in oklch, var(--color-accent) 60%, transparent);
		color: var(--color-accent);
		font-weight: 600;
	}

	.chip-label {
		overflow: hidden;
		text-overflow: ellipsis;
		max-width: 80px;
	}

	.chip-clear {
		display: flex;
		align-items: center;
		justify-content: center;
		width: 14px;
		height: 14px;
		border-radius: 50%;
		background: color-mix(in oklch, var(--color-accent) 20%, transparent);
		cursor: pointer;
		flex-shrink: 0;
	}

	.chevron-wrap {
		display: flex;
		align-items: center;
		flex-shrink: 0;
	}

	/* ── 14 Post card replica (class names copied from PostCard) ────────── */
	.pc-grid {
		display: grid;
		grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
		gap: 0 1.5rem;
	}

	.post-card {
		position: relative;
		display: flex;
		align-items: flex-start;
		padding: var(--postcard-pad-top, 12px) var(--postcard-pad-x, 6px)
			var(--postcard-pad-bottom, 4px);
		border-bottom: 1px solid var(--color-base-300);
		transition: background 120ms ease;
	}

	.post-card:hover {
		background: var(--color-base-200);
		border-radius: var(--ui-hover-radius, var(--ui-radius-lg));
	}

	.post-content {
		flex: 1;
		min-width: 0;
	}

	.cover-image {
		border-radius: var(--cover-image-radius, var(--ui-radius-sm));
		flex-shrink: 0;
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

	.cover-ph {
		background: linear-gradient(
			135deg,
			color-mix(in oklch, var(--color-accent) 55%, var(--color-base-300)),
			color-mix(in oklch, var(--ui-accent-secondary) 55%, var(--color-base-300))
		);
	}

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

	.feed-icon--ph {
		display: flex;
		align-items: center;
		justify-content: center;
		background: color-mix(in oklch, var(--color-accent) 14%, transparent);
		color: var(--color-accent);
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
		color: var(--ui-text-faint);
		flex-shrink: 0;
	}

	.author {
		font-size: 11.5px;
		color: var(--ui-text-subtle);
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
		flex: 0 1 auto;
		min-width: 0;
	}

	.pub-date {
		margin-left: auto;
		font-size: 11px;
		color: var(--ui-text-subtle);
		white-space: nowrap;
		flex-shrink: 0;
		padding-left: 8px;
	}

	.title-link {
		font-family: var(--font-post-title);
		font-size: calc(16px * var(--postcard-title-scale, 1));
		font-weight: var(--postcard-title-weight, 500);
		line-height: 1.4;
		margin: 0 0 6px;
		color: var(--color-base-content);
		display: -webkit-box;
		-webkit-line-clamp: 3;
		line-clamp: 3;
		-webkit-box-orient: vertical;
		overflow: hidden;
	}

	.description {
		font-family: var(--font-article-body);
		font-size: calc(13.5px * var(--postcard-desc-scale, 1));
		font-weight: 400;
		line-height: 1.5;
		letter-spacing: var(--article-letter-spacing, normal);
		color: var(--ui-text-muted);
		margin: 0 0 8px;
		display: -webkit-box;
		-webkit-line-clamp: var(--desc-lines, 2);
		line-clamp: var(--desc-lines, 2);
		-webkit-box-orient: vertical;
		overflow: hidden;
	}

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
	}

	.tag-chip--auto {
		border: 1px dashed color-mix(in oklch, var(--chip-color) 50%, transparent);
		opacity: 0.85;
	}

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
		border-radius: var(--ui-radius-xs);
		border: none;
		background: transparent;
		color: var(--ui-text-muted);
		cursor: pointer;
		padding: 0;
		transition: background 120ms, color 120ms;
	}

	.action-btn:hover {
		background: color-mix(in oklch, var(--color-base-content) 8%, transparent);
		color: var(--color-base-content);
	}

	.action-btn:active {
		transform: scale(0.88);
	}

	.action-active {
		color: var(--color-error) !important;
	}

	.score-pill {
		flex-shrink: 0;
		margin-left: 4px;
		padding: 1px 6px;
		border-radius: var(--ui-radius-full);
		font-size: 10px;
		font-family: var(--font-mono);
		line-height: 1.6;
		user-select: none;
		background: color-mix(in oklch, var(--color-base-content) 10%, transparent);
		color: var(--ui-text-subtle);
	}

	.score-pill-mid {
		color: var(--color-accent);
		background: color-mix(in oklch, var(--color-accent) 14%, transparent);
	}

	.score-pill-high {
		color: var(--color-success, var(--color-accent));
		background: color-mix(in oklch, var(--color-success, var(--color-accent)) 16%, transparent);
	}

	/* ── 15 Followers list replica (class names copied from FollowersTab) ── */
	.fol-stage {
		display: grid;
		gap: 2.5rem;
		max-width: 30rem;
	}

	.folder-row {
		display: flex;
		align-items: center;
		gap: 4px;
		padding: 9px 2px 9px 0;
		transition: background 150ms ease;
	}

	.folder-row:hover {
		background: color-mix(in oklch, var(--color-base-content) 4%, transparent);
	}

	.chevron-btn {
		display: flex;
		align-items: center;
		justify-content: center;
		flex-shrink: 0;
		width: 20px;
		height: 20px;
		border: none;
		background: transparent;
		color: color-mix(in oklch, var(--color-base-content) 38%, transparent);
		cursor: pointer;
		padding: 0;
		border-radius: var(--ui-radius-xs);
		transition: background 120ms ease, color 120ms ease;
	}

	.chevron-btn:hover {
		background: color-mix(in oklch, var(--color-base-content) 10%, transparent);
		color: var(--color-base-content);
	}

	.folder-name {
		font-size: 11px;
		font-weight: 700;
		text-transform: uppercase;
		letter-spacing: 0.07em;
		color: color-mix(in oklch, var(--color-base-content) 55%, transparent);
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
		min-width: 0;
		flex: 1;
	}

	.folder-badge {
		font-size: 10.5px;
		font-weight: 600;
		color: color-mix(in oklch, var(--color-accent) 80%, transparent);
		background: color-mix(in oklch, var(--color-accent) 10%, transparent);
		padding: 1px 7px;
		border-radius: var(--ui-radius-lg);
		line-height: 1.7;
		flex-shrink: 0;
	}

	.feed-list {
		list-style: none;
		margin: 0;
		padding: 0;
	}

	.feed-row {
		display: flex;
		align-items: center;
		gap: 8px;
		padding: 9px 2px 9px 0;
		cursor: pointer;
		transition: background 150ms ease;
		border-bottom: 1px solid color-mix(in oklch, var(--color-base-300) 35%, transparent);
	}

	.feed-row:last-child {
		border-bottom: none;
	}

	.feed-row:hover {
		background: color-mix(in oklch, var(--color-base-content) 4%, transparent);
	}

	.drag-handle {
		display: flex;
		align-items: center;
		justify-content: center;
		flex-shrink: 0;
		color: color-mix(in oklch, var(--color-base-content) 28%, transparent);
		cursor: grab;
	}

	.feed-row:hover .drag-handle {
		color: color-mix(in oklch, var(--color-base-content) 50%, transparent);
	}

	.feed-favicon-fallback {
		width: 16px;
		height: 16px;
		display: flex;
		align-items: center;
		justify-content: center;
		color: var(--color-accent);
		opacity: 0.9;
		background: color-mix(in srgb, var(--color-accent) 14%, transparent);
		border-radius: var(--ui-radius-xs);
		flex-shrink: 0;
	}

	.feed-label {
		flex: 1;
		font-size: 13px;
		font-weight: 500;
		color: var(--color-base-content);
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
		line-height: 1.35;
	}

	.unread-badge {
		font-size: 10.5px;
		font-weight: 600;
		color: color-mix(in oklch, var(--color-accent) 60%, var(--color-base-content));
		background: color-mix(in oklch, var(--color-accent) 12%, transparent);
		border: 1px solid color-mix(in oklch, var(--color-accent) 28%, transparent);
		padding: 1px 6px;
		border-radius: var(--ui-radius-lg);
		line-height: 1.7;
		min-width: 20px;
		text-align: center;
		flex-shrink: 0;
	}

	.feed-error-badge {
		display: flex;
		align-items: center;
		flex-shrink: 0;
		color: var(--color-error);
		cursor: pointer;
		border: none;
		background: transparent;
		padding: 0;
	}

	.more-btn {
		display: flex;
		align-items: center;
		justify-content: center;
		width: 24px;
		height: 24px;
		border-radius: var(--ui-radius-xs);
		border: none;
		background: transparent;
		color: color-mix(in oklch, var(--color-base-content) 55%, transparent);
		cursor: pointer;
		opacity: 0;
		padding: 0;
		transition: opacity 120ms ease, background 120ms ease, color 120ms ease;
	}

	.folder-row:hover .more-btn,
	.feed-row:hover .more-btn {
		opacity: 1;
	}

	.more-btn:hover {
		background: color-mix(in oklch, var(--color-base-content) 10%, transparent);
		color: var(--color-base-content);
	}

	.state-center {
		display: flex;
		flex-direction: column;
		align-items: center;
		gap: 10px;
		padding: 32px 0;
	}

	.empty-icon {
		display: flex;
		color: color-mix(in oklch, var(--color-base-content) 30%, transparent);
	}

	.state-empty {
		font-size: 14px;
		color: color-mix(in oklch, var(--color-base-content) 45%, transparent);
		margin: 0;
	}

	.empty-cta {
		display: flex;
		align-items: center;
		gap: 5px;
		margin-top: 6px;
		padding: 7px 14px;
		border-radius: var(--ui-radius-sm);
		border: 1.5px solid var(--color-accent);
		background: var(--color-accent);
		color: var(--color-accent-content);
		font-family: var(--font-ui);
		font-size: 13px;
		font-weight: 600;
		cursor: pointer;
		transition: opacity var(--ui-dur-2) var(--ui-ease);
	}

	.empty-cta:hover {
		opacity: 0.85;
	}

	/* ── 16 Search tab replica (class names copied from s/[query]) ───────── */
	.search-replica {
		max-width: 40rem;
	}

	.search-row {
		display: flex;
		align-items: center;
		gap: 10px;
	}

	.search-form {
		flex: 1;
		width: 100%;
	}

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

	.search-wrap:focus-within {
		background: var(--color-base-100);
		border-color: var(--color-accent);
		box-shadow: 0 0 0 3px color-mix(in oklch, var(--color-accent) 15%, transparent);
	}

	.search-wrap :global(svg) {
		flex-shrink: 0;
		color: var(--color-accent);
	}

	.search-input {
		flex: 1;
		min-width: 0;
		font-size: 14px;
		color: var(--color-base-content);
		line-height: 1;
	}

	.tab-bar {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 10px;
		padding: 16px 0 12px;
	}

	.results-meta {
		font-size: 13px;
		color: color-mix(in oklch, var(--color-base-content) 40%, transparent);
		margin: 0 0 0 auto;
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

	.results-wrap {
		border-top: 1px solid var(--color-base-300);
	}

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

	.sub-fallback {
		width: 28px;
		height: 28px;
		border-radius: var(--ui-radius-xs);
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
		font-family: var(--font-ui);
		white-space: nowrap;
		transition: background 0.15s, border-color 0.15s, color 0.15s;
	}

	.btn-search-online:hover {
		background: color-mix(in oklch, var(--color-accent) 10%, transparent);
		border-color: color-mix(in oklch, var(--color-accent) 60%, transparent);
		color: var(--color-accent);
	}

	/* ── Composite ───────────────────────────────────────────────────────── */
	.composite {
		padding: 1.5rem 1.75rem;
	}

	.composite-head {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		justify-content: space-between;
		gap: 0.75rem;
		margin-bottom: 1rem;
	}

	.composite-title {
		font-family: var(--font-post-title);
		font-size: clamp(1.375rem, 3vw, 1.75rem);
		font-weight: 500;
		line-height: 1.25;
		letter-spacing: var(--ui-title-tracking);
		margin: 0 0 0.6rem;
	}

	.composite-body {
		font-family: var(--font-article-body);
		font-size: 1rem;
		line-height: 1.7;
		color: var(--ui-text-muted);
		max-width: 46rem;
		margin: 0 0 1rem;
	}

	.composite-foot {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		justify-content: space-between;
		gap: 0.75rem;
	}

	.composite-meta {
		font-size: 0.75rem;
		color: var(--ui-text-subtle);
	}

	.composite-actions {
		display: flex;
		align-items: center;
		gap: 0.35rem;
	}

	/* ── Footer ──────────────────────────────────────────────────────────── */
	.foot {
		margin-top: 5rem;
	}

	.foot p {
		font-size: 0.8125rem;
		padding-top: 1rem;
	}

	.foot code {
		font-family: var(--font-mono);
		font-size: 0.75rem;
	}

	@media (prefers-reduced-motion: reduce) {
		.seg button,
		.switch,
		.switch::after,
		.row-item,
		.row-actions,
		.motion-tile {
			transition: none;
		}

		.motion-row:hover .motion-tile {
			transform: none;
		}
	}
</style>
