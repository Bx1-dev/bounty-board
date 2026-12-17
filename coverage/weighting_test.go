package coverage

import (
	"os"
	"testing"
)

func TestWeightedCoverage(t *testing.T) {
	// Create a mock coverprofile
	content := "mode: set\nfile.go:1.2,2.3 10 1\nfile.go:3.4,4.5 10 0"
	tmpFile := "test_cover.out"
	os.WriteFile(tmpFile, []byte(content), 0644)
	defer os.Remove(tmpFile)

	percent, err := WeightedCoverage(tmpFile)
	if err != nil {
		t.Fatalf("Expected no error, got %v", err)
	}

	// 10 covered out of 20 total = 50%
	if percent != 50.0 {
		t.Errorf("Expected 50.0%%, got %f%%", percent)
	}
}
