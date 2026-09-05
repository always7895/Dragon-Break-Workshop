// Command modops-workflow-acceptance reads explicit private policy and qualifies
// development evidence through bounded read-only GitHub API requests.
package main

import (
	"context"
	"encoding/json"
	"flag"
	"os"
	"os/signal"

	"skyrimmodops/supervisor/internal/jsonx"
	"skyrimmodops/supervisor/internal/workflowacceptance"
)

func main() {
	path := flag.String("policy", "", "explicit policy JSON file (required)")
	flag.Parse()
	fail := func(reason string) {
		_ = json.NewEncoder(os.Stdout).Encode(workflowacceptance.Result{Reason: reason})
		os.Exit(1)
	}
	if *path == "" || flag.NArg() != 0 {
		fail("POLICY_REQUIRED")
	}
	data, err := jsonx.ReadFileBytes(*path, 1<<20)
	if err != nil {
		fail("POLICY_READ_LIMIT_OR_FAILURE")
	}
	var policy workflowacceptance.Policy
	if workflowacceptance.Decode(data, &policy, true) != nil {
		fail("POLICY_JSON_INVALID")
	}
	token := os.Getenv("GH_TOKEN")
	if token == "" {
		token = os.Getenv("GITHUB_TOKEN")
	}
	if token == "" {
		fail("API_CREDENTIAL_MISSING")
	}
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt)
	defer stop()
	result, err := workflowacceptance.NewClient(token).Accept(ctx, policy)
	if json.NewEncoder(os.Stdout).Encode(result) != nil {
		os.Exit(1)
	}
	if err != nil {
		os.Exit(1)
	}
}
