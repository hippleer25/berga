/**
 * Tag hierarchy ordering: renders a flat tag list depth-first from the
 * roots so pickers and menus can show parent → child nesting with a
 * per-item depth for indentation. Tags outside any root chain (corrupt
 * parent data, cycles) fall back to the end of the list at depth 0.
 */

export interface TagLike {
	id: number;
	name: string;
	color?: string;
	parent_tag_id?: number | null;
}

export interface TagTreeItem<T> {
	tag: T;
	depth: number;
}

export function orderTagsHierarchically<T extends TagLike>(tags: T[]): TagTreeItem<T>[] {
	const childrenOf = new Map<number | null, T[]>();
	for (const t of tags) {
		const key = t.parent_tag_id ?? null;
		// Unknown/cyclic parents are treated as roots to avoid dropped tags.
		if (key !== null && !tags.some((c) => c.id === key)) {
			childrenOf.set(null, [...(childrenOf.get(null) || []), t]);
		} else {
			const list = childrenOf.get(key) || [];
			list.push(t);
			childrenOf.set(key, list);
		}
	}
	for (const list of childrenOf.values()) list.sort((a, b) => a.name.localeCompare(b.name));
	const out: TagTreeItem<T>[] = [];
	const visit = (parent: number | null, depth: number) => {
		for (const t of childrenOf.get(parent) || []) {
			out.push({ tag: t, depth });
			visit(t.id, depth + 1);
		}
	};
	visit(null, 0);
	if (out.length < tags.length) {
		const visited = new Set(out.map((n) => n.tag.id));
		for (const t of tags) if (!visited.has(t.id)) out.push({ tag: t, depth: 0 });
	}
	return out;
}
