package coverage

import (
	"bufio"
	"fmt"
	"os"
	"strconv"
	"strings"
)

// WeightedCoverage calculates the coverage percentage based on statement counts
// rather than simple block counts.
func WeightedCoverage(profilePath string) (float64, error) {
	file, err := os.Open(profilePath)
	if err != nil {
		return 0, err
	}
	defer file.Close()

	var totalStatements int64
	var coveredStatements int64

	scanner := bufio.NewScanner(file)
	for scanner.Scan() {
		line := scanner.Text()
		if strings.HasPrefix(line, "mode:") {
			continue
		}

		// Format: name.go:line.col,line.col numstmt count
		parts := strings.Fields(line)
		if len(parts) != 3 {
			continue
		}

		numStmt, err := strconv.ParseInt(parts[1], 10, 64)
		if err != nil {
			continue
		}

		count, err := strconv.ParseInt(parts[2], 10, 64)
		if err != nil {
			continue
		}

		totalStatements += numStmt
		if count > 0 {
			coveredStatements += numStmt
		}
	}

	if totalStatements == 0 {
		return 0, nil
	}

	return (float64(coveredStatements) / float64(totalStatements)) * 100, nil
}
