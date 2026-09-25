package main

import (
	"go/ast"
	"go/parser"
	"go/token"
	"testing"
)

// TestCLIInputsUseBoundedReader is a static wiring check only: it verifies the
// AST of main.go, not memory behavior or runtime bounds. It does not prove
// runtime safety.
func TestCLIInputsUseBoundedReader(t *testing.T) {
	fset := token.NewFileSet()
	file, err := parser.ParseFile(fset, "main.go", nil, 0)
	if err != nil {
		t.Fatalf("parse main.go: %v", err)
	}

	sawOSReadFile := false
	boundedCalls := 0

	ast.Inspect(file, func(n ast.Node) bool {
		call, ok := n.(*ast.CallExpr)
		if !ok {
			return true
		}
		sel, ok := call.Fun.(*ast.SelectorExpr)
		if !ok {
			return true
		}
		pkg, ok := sel.X.(*ast.Ident)
		if !ok {
			return true
		}
		if pkg.Name == "os" && sel.Sel.Name == "ReadFile" {
			sawOSReadFile = true
			return true
		}
		if pkg.Name != "jsonx" || sel.Sel.Name != "ReadFileBytes" {
			return true
		}

		boundedCalls++

		if len(call.Args) != 2 {
			t.Errorf("jsonx.ReadFileBytes call must have exactly 2 arguments, got %d", len(call.Args))
			return true
		}

		second, ok := call.Args[1].(*ast.BinaryExpr)
		if !ok {
			t.Errorf("jsonx.ReadFileBytes second argument must be an *ast.BinaryExpr, got %T", call.Args[1])
			return true
		}
		if second.Op != token.SHL {
			t.Errorf("jsonx.ReadFileBytes bound must be a token.SHL (<<) expression, got %s", second.Op)
			return true
		}

		base, ok := second.X.(*ast.BasicLit)
		if !ok {
			t.Errorf("jsonx.ReadFileBytes shift base must be an *ast.BasicLit, got %T", second.X)
			return true
		}
		if base.Kind != token.INT {
			t.Errorf("jsonx.ReadFileBytes shift base must be a token.INT BasicLit, got %s", base.Kind)
			return true
		}
		if base.Value != "16" {
			t.Errorf("jsonx.ReadFileBytes shift base must be 16, got %q", base.Value)
			return true
		}

		expo, ok := second.Y.(*ast.BasicLit)
		if !ok {
			t.Errorf("jsonx.ReadFileBytes shift exponent must be an *ast.BasicLit, got %T", second.Y)
			return true
		}
		if expo.Kind != token.INT {
			t.Errorf("jsonx.ReadFileBytes shift exponent must be a token.INT BasicLit, got %s", expo.Kind)
			return true
		}
		if expo.Value != "20" {
			t.Errorf("jsonx.ReadFileBytes shift exponent must be 20, got %q", expo.Value)
			return true
		}

		return true
	})

	if sawOSReadFile {
		t.Errorf("main.go must not call os.ReadFile; use bounded jsonx.ReadFileBytes instead")
	}
	if boundedCalls != 1 {
		t.Errorf("expected exactly 1 jsonx.ReadFileBytes calls in main.go, got %d", boundedCalls)
	}
}
