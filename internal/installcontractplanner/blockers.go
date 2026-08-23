package installcontractplanner

import "sort"

func addBlocker(blocked map[string]map[string]struct{}, modID, code string) {
	set := blocked[modID]
	if set == nil {
		set = map[string]struct{}{}
		blocked[modID] = set
	}
	set[code] = struct{}{}
}

func flattenBlocked(blocked map[string]map[string]struct{}) []BlockedMod {
	ids := make([]string, 0, len(blocked))
	for id := range blocked {
		ids = append(ids, id)
	}
	sort.Strings(ids)
	out := make([]BlockedMod, 0, len(ids))
	for _, id := range ids {
		codes := make([]string, 0, len(blocked[id]))
		for code := range blocked[id] {
			codes = append(codes, code)
		}
		sort.Strings(codes)
		out = append(out, BlockedMod{ModID: id, Codes: codes})
	}
	return out
}

func contractSetSHA(out OutputDocument) (string, error) {
	copy := out
	copy.ContractSetSHA256 = ""
	return canonicalSHA(copy)
}
