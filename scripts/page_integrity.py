from collections import defaultdict


def group_repeats(pages: dict[int, str]) -> list[list[int]]:
    groups: dict[str, list[int]] = defaultdict(list)
    for page_num in sorted(pages):
        normalized = " ".join(pages[page_num].lower().split())
        groups[normalized].append(page_num)
    return sorted((nums for nums in groups.values() if len(nums) >= 3), key=lambda g: g[0])
