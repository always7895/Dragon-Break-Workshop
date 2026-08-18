package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"os"
	"path/filepath"

	"skyrimmodops/supervisor/internal/atomicx"
	"skyrimmodops/supervisor/internal/v450event89auth"
)

func main() {
	fs := flag.NewFlagSet("modops-event89-auth-verifier", flag.ExitOnError)
	root := fs.String("package-root", ".", "package root containing Event89 contract, artifact, Event88 receipt, and Event62 source seal")
	out := fs.String("out", "", "optional result directory")
	_ = fs.Parse(os.Args[1:])

	r, err := v450event89auth.Verify(*root)
	if err != nil {
		fmt.Fprintln(os.Stderr, "EVENT89_HUMAN_AUTHORIZATION=FAIL_CLOSED:", err)
		os.Exit(1)
	}
	if *out != "" {
		p := filepath.Join(*out, "event89-human-authorization-verification.json")
		if err := atomicx.WriteJSON(p, r); err != nil {
			fmt.Fprintln(os.Stderr, "EVENT89_HUMAN_AUTHORIZATION=FAIL_CLOSED:", err)
			os.Exit(1)
		}
		fmt.Println("EVENT89_VERIFICATION_ARTIFACT=" + p)
	}
	enc := json.NewEncoder(os.Stdout)
	enc.SetIndent("", "  ")
	if err := enc.Encode(r); err != nil {
		fmt.Fprintln(os.Stderr, "EVENT89_HUMAN_AUTHORIZATION=FAIL_CLOSED:", err)
		os.Exit(1)
	}
	fmt.Println("EVENT89_HUMAN_AUTHORIZATION=PASS_ACCEPTED_REVIEW_ONLY_NO_PRODUCTION_AUTH")
	fmt.Println("HUMAN_AUTHORIZATION_ARTIFACT_ACCEPTED=true")
	fmt.Println("PRODUCTION_COMMIT_COMMAND_AVAILABLE=false")
	fmt.Println("PRODUCTION_AUTHORIZATION_GATE_AUTHORIZED=false")
	fmt.Println("PRODUCTION_FORMAL_PROFILE_WRITE_AUTHORIZED=false")
	fmt.Println("MOD_ACTIVATION=false")
	fmt.Println("PRODUCTION_MOD_ACTIVATION_AUTHORIZED=false")
	fmt.Println("LOOT_CANDIDATE_SORT_AUTHORIZED=false")
	fmt.Println("LOAD_ORDER_APPLY_AUTHORIZED=false")
	fmt.Println("CLOUD_AUTOMATIC_INVOCATION=false")
	fmt.Println("NEXT_GATE=REQUIRE_SEPARATE_PRODUCTION_AUTHORIZATION_DECISION_BEFORE_ANY_PRODUCTION_WRITE")
}
