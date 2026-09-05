package workflowacceptance

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"reflect"
	"sort"
	"strconv"
	"strings"
	"time"
)

const maxPages = 10
const maxItems = 1000
const maxBody = 2 << 20

// Client separates HTTP from selection. Production always uses api.github.com;
// tests inject a local server, clock and deadlines. Redirects are never followed.
type Client struct {
	BaseURL        string
	Token          string
	HTTP           *http.Client
	Now            func() time.Time
	RequestTimeout time.Duration
	TotalTimeout   time.Duration
}

func NewClient(token string) *Client { return &Client{BaseURL: "https://api.github.com", Token: token} }
func (c *Client) now() time.Time {
	if c.Now != nil {
		return c.Now().UTC()
	}
	return time.Now().UTC()
}
func (c *Client) get(ctx context.Context, path string, dst any) (http.Header, error) {
	base, err := url.Parse(c.BaseURL)
	if err != nil || base.Host == "" || base.User != nil || base.RawQuery != "" || base.Fragment != "" || (base.Scheme != "https" && base.Scheme != "http") {
		return nil, failure("API_AUTHORITY_INVALID")
	}
	u, err := url.Parse(path)
	if err != nil {
		return nil, failure("API_URL_INVALID")
	}
	u = base.ResolveReference(u)
	if u.Scheme != base.Scheme || u.Host != base.Host || u.User != nil || u.Fragment != "" || !strings.HasPrefix(u.Path, "/repos/") {
		return nil, failure("API_ORIGIN_MISMATCH")
	}
	deadline := c.RequestTimeout
	if deadline <= 0 || deadline > 15*time.Second {
		deadline = 15 * time.Second
	}
	requestCtx, cancel := context.WithTimeout(ctx, deadline)
	defer cancel()
	req, err := http.NewRequestWithContext(requestCtx, http.MethodGet, u.String(), nil)
	if err != nil {
		return nil, failure("API_REQUEST_INVALID")
	}
	req.Header.Set("Accept", "application/vnd.github+json")
	req.Header.Set("X-GitHub-Api-Version", "2022-11-28")
	if c.Token != "" {
		req.Header.Set("Authorization", "Bearer "+c.Token)
	}
	client := http.Client{}
	if c.HTTP != nil {
		client = *c.HTTP
	}
	client.CheckRedirect = func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }
	response, err := client.Do(req)
	if err != nil {
		if requestCtx.Err() != nil {
			return nil, failure("API_DEADLINE_EXCEEDED")
		}
		return nil, failure("API_REQUEST_FAILED")
	}
	defer response.Body.Close()
	if response.StatusCode != 200 {
		return nil, failure("API_HTTP_NON_SUCCESS")
	}
	data, err := io.ReadAll(io.LimitReader(response.Body, maxBody+1))
	if err != nil {
		return nil, failure("API_BODY_INCOMPLETE")
	}
	if len(data) > maxBody {
		return nil, failure("API_BODY_LIMIT")
	}
	if err := Decode(data, dst, false); err != nil {
		return nil, err
	}
	return response.Header, nil
}

// Pagination follows only the next numeric page for the original filtered URL.
// Counts at the GitHub filtered-search cap cannot establish completeness.
func nextPage(header http.Header, current string, page int) (string, error) {
	links := header.Values("Link")
	if len(links) == 0 {
		return "", nil
	}
	var next string
	seenRelations := map[string]bool{}
	lastPage := page
	for _, line := range links {
		for _, part := range strings.Split(line, ",") {
			part = strings.TrimSpace(part)
			pieces := strings.Split(part, ";")
			if len(pieces) != 2 || !strings.HasPrefix(pieces[0], "<") || !strings.HasSuffix(pieces[0], ">") {
				return "", failure("PAGINATION_LINK_INVALID")
			}
			relation := strings.TrimSpace(pieces[1])
			if seenRelations[relation] {
				return "", failure("PAGINATION_DUPLICATE_RELATION")
			}
			seenRelations[relation] = true
			if relation != "rel=\"next\"" && relation != "rel=\"last\"" && relation != "rel=\"first\"" && relation != "rel=\"prev\"" {
				return "", failure("PAGINATION_REL_INVALID")
			}
			candidate := strings.TrimSuffix(strings.TrimPrefix(pieces[0], "<"), ">")
			old, err := url.Parse(current)
			if err != nil {
				return "", failure("PAGINATION_URL_INVALID")
			}
			u, err := url.Parse(candidate)
			if err != nil {
				return "", failure("PAGINATION_URL_INVALID")
			}
			if !u.IsAbs() || u.Scheme != old.Scheme || u.Host != old.Host || u.Path != old.Path || u.User != nil || u.Fragment != "" {
				return "", failure("PAGINATION_ORIGIN_MISMATCH")
			}
			q := u.Query()
			n, err := strconv.Atoi(q.Get("page"))
			if err != nil || n <= 0 || len(q["page"]) != 1 {
				return "", failure("PAGINATION_PAGE_INVALID")
			}
			q.Del("page")
			original := old.Query()
			original.Del("page")
			if q.Encode() != original.Encode() {
				return "", failure("PAGINATION_FILTER_CHANGED")
			}
			switch relation {
			case "rel=\"first\"":
				if n != 1 {
					return "", failure("PAGINATION_FIRST_INVALID")
				}
			case "rel=\"prev\"":
				if n != page-1 {
					return "", failure("PAGINATION_PREVIOUS_INVALID")
				}
			case "rel=\"last\"":
				if n < page || n > maxPages {
					return "", failure("PAGINATION_LAST_INVALID")
				}
				lastPage = n
			}
			if relation == "rel=\"next\"" {
				if next != "" || n != page+1 {
					return "", failure("PAGINATION_REPEATED_OR_SKIPPED")
				}
				next = candidate
			}
		}
	}
	if next == "" && lastPage > page {
		return "", failure("PAGINATION_NEXT_MISSING")
	}
	return next, nil
}

// Pagination records the validated completeness envelope for every ordered page.
// The page number is its index plus one; URL origin/filter/sequence checks occur
// before recording HasNext. API fields outside the model are not snapshot data.
type paginationPage struct {
	TotalCount int
	ItemCount  int
	HasNext    bool
}

type pagination []paginationPage

func (c *Client) list(ctx context.Context, path, key string) ([]json.RawMessage, pagination, error) {
	var pages pagination
	u, err := url.Parse(c.BaseURL + path)
	if err != nil {
		return nil, nil, failure("API_URL_INVALID")
	}
	q := u.Query()
	q.Set("per_page", "100")
	q.Set("page", "1")
	u.RawQuery = q.Encode()
	current := u.String()
	total := -1
	items := []json.RawMessage{}
	for page := 1; page <= maxPages; page++ {
		var envelope map[string]json.RawMessage
		header, err := c.get(ctx, current, &envelope)
		if err != nil {
			return nil, nil, err
		}
		var count int
		raw, ok := envelope["total_count"]
		if !ok || string(raw) == "null" || json.Unmarshal(raw, &count) != nil || count < 0 || count >= maxItems {
			return nil, nil, failure("PAGINATION_COUNT_MISSING_OR_CAPPED")
		}
		if total < 0 {
			total = count
		} else if total != count {
			return nil, nil, failure("PAGINATION_TOTAL_CHANGED")
		}
		raw, ok = envelope[key]
		if !ok || string(raw) == "null" {
			return nil, nil, failure("PAGINATION_ITEMS_MISSING")
		}
		var part []json.RawMessage
		if json.Unmarshal(raw, &part) != nil || len(part) > 100 {
			return nil, nil, failure("PAGINATION_ITEMS_INVALID")
		}
		items = append(items, part...)
		if len(items) > total || len(items) > maxItems {
			return nil, nil, failure("PAGINATION_COUNT_MISMATCH")
		}
		next, err := nextPage(header, current, page)
		if err != nil {
			return nil, nil, err
		}
		pages = append(pages, paginationPage{TotalCount: count, ItemCount: len(part), HasNext: next != ""})
		if next == "" {
			if len(items) != total {
				return nil, nil, failure("PAGINATION_TRUNCATED")
			}
			return items, pages, nil
		}
		if len(part) == 0 || len(items) >= total {
			return nil, nil, failure("PAGINATION_EXTRANEOUS_PAGE")
		}
		current = next
	}
	return nil, nil, failure("PAGINATION_BUDGET_EXHAUSTED")
}

type snapshot struct {
	Runs          []Run
	Discovery     Run
	Run           Run
	Attempt       Run
	Jobs          []Job
	RunPagination pagination
	JobPagination pagination
}

func (c *Client) snapshot(ctx context.Context, p Policy, lane Lane) (snapshot, time.Time, error) {
	var out snapshot
	prefix := "/repos/" + p.Repository + "/actions/"
	raw, pages, err := c.list(ctx, fmt.Sprintf("%sworkflows/%d/runs?head_sha=%s&event=%s", prefix, lane.WorkflowID, url.QueryEscape(p.Head), url.QueryEscape(lane.Event)), "workflow_runs")
	if err != nil {
		return out, time.Time{}, err
	}
	out.RunPagination = pages
	for _, data := range raw {
		var run Run
		if err := Decode(data, &run, false); err != nil {
			return out, time.Time{}, err
		}
		out.Runs = append(out.Runs, run)
	}
	selected, err := latest(out.Runs, p, lane)
	if err != nil {
		return out, time.Time{}, err
	}
	path := fmt.Sprintf("%sruns/%d", prefix, selected.ID)
	var run, attempt Run
	if _, err = c.get(ctx, path, &run); err != nil {
		return out, time.Time{}, err
	}
	if !sameRunIdentity(selected, run) {
		return out, time.Time{}, failure("RUN_CHANGED_OR_DETAIL_MISMATCH")
	}
	attemptPath := fmt.Sprintf("%s/attempts/%d", path, selected.Attempt)
	if _, err = c.get(ctx, attemptPath, &attempt); err != nil {
		return out, time.Time{}, err
	}
	if !sameRunIdentity(run, attempt) {
		return out, time.Time{}, failure("ATTEMPT_CHANGED_OR_IDENTITY_MISMATCH")
	}
	out.Discovery = selected
	out.Run = run
	out.Attempt = attempt
	raw, out.JobPagination, err = c.list(ctx, attemptPath+"/jobs", "jobs")
	if err != nil {
		return out, time.Time{}, err
	}
	for _, data := range raw {
		var job Job
		if err := Decode(data, &job, false); err != nil {
			return out, time.Time{}, err
		}
		out.Jobs = append(out.Jobs, job)
	}
	var completion time.Time
	for _, observation := range []Run{out.Discovery, out.Run, out.Attempt} {
		completion, err = qualify(observation, out.Jobs, p, lane)
		if err != nil {
			return out, time.Time{}, err
		}
	}
	sort.Slice(out.Runs, func(i, j int) bool { return out.Runs[i].ID < out.Runs[j].ID })
	sort.Slice(out.Jobs, func(i, j int) bool { return out.Jobs[i].ID < out.Jobs[j].ID })
	return out, completion, nil
}
func (s snapshot) digest() string {
	data, _ := json.Marshal(s)
	digest := sha256.Sum256(data)
	return hex.EncodeToString(digest[:])
}

func (c *Client) Accept(ctx context.Context, p Policy) (result Result, err error) {
	result = Result{Reason: "FAIL_CLOSED", Role: p.Role, Head: p.Head}
	defer func() {
		result.ObservedAt = c.now()
		if err != nil {
			result.Reason = err.Error()
			result.Lanes = nil
		}
	}()
	if err = p.Validate(c.now()); err != nil {
		return result, err
	}
	timeout := c.TotalTimeout
	if timeout <= 0 || timeout > 120*time.Second {
		timeout = 120 * time.Second
	}
	ctx, cancel := context.WithTimeout(ctx, timeout)
	defer cancel()
	snapshots := make([]snapshot, len(p.Lanes))
	for i, lane := range p.Lanes {
		var completion time.Time
		snapshots[i], completion, err = c.snapshot(ctx, p, lane)
		if err != nil {
			return result, err
		}
		result.Lanes = append(result.Lanes, Evidence{lane.WorkflowID, snapshots[i].Run.ID, snapshots[i].Run.Attempt, completion, snapshots[i].digest()})
	}
	for i, lane := range p.Lanes {
		var final snapshot
		final, _, err = c.snapshot(ctx, p, lane)
		if err != nil {
			return result, err
		}
		if final.digest() != result.Lanes[i].SnapshotSHA256 || !reflect.DeepEqual(final, snapshots[i]) {
			err = failure("EVIDENCE_CHANGED_DURING_VALIDATION")
			return result, err
		}
	}
	if ctx.Err() != nil {
		err = failure("SELECTOR_DEADLINE_EXCEEDED")
		return result, err
	}
	if err = p.Validate(c.now()); err != nil {
		return result, err
	}
	result.Reason = "DEVELOPMENT_EVIDENCE_PASS"
	return result, nil
}
