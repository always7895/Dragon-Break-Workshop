package localizationcoverage

import "regexp"

// aliasGlobalTokenRe matches exact, case-sensitive, nonempty, single-line
// <Alias=...> and <Global=...> tags; payloads exclude angle brackets and CR/LF.
var aliasGlobalTokenRe = regexp.MustCompile(`<(Alias|Global)=([^<>\r\n]+)>`)

// preservesAliasGlobalTokens reports whether source and target carry the same
// multiset of Alias/Global tokens: order may change, spelling and multiplicity
// may not. Bounded exact-token comparison only; no normalization is applied.
func preservesAliasGlobalTokens(source, target string) bool {
	counts := make(map[string]int)
	for _, m := range aliasGlobalTokenRe.FindAllString(source, -1) {
		counts[m]++
	}
	for _, m := range aliasGlobalTokenRe.FindAllString(target, -1) {
		counts[m]--
	}
	for _, n := range counts {
		if n != 0 {
			return false
		}
	}
	return true
}
