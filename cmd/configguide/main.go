package main

import (
    "bufio"
    "encoding/json"
    "fmt"
    "io"
    "os"
    "strings"
)

type Guide struct {
    TitleEN string `json:"title_en"`
    TitleCN string `json:"title_cn"`
    BodyEN  string `json:"body_en"`
    BodyCN  string `json:"body_cn"`
}

func loadGuide(r io.Reader) ([]Guide, error) {
    var guides []Guide
    decoder := json.NewDecoder(r)
    if err := decoder.Decode(&guides); err != nil {
        return nil, err
    }
    return guides, nil
}

func translateENtoCN(en string) (string, error) {
    // Placeholder for real translation logic. In production this would call an
    // external service (e.g., Google Translate) or a local model. For the
    // purpose of this repository we perform a deterministic mock translation
    // by reversing the string and appending a marker.
    // This deterministic behavior ensures repeatable tests.
    r := []rune(en)
    for i, j := 0, len(r)-1; i < j; i, j = i+1, j-1 {
        r[i], r[j] = r[j], r[i]
    }
    return string(r) + "[CN]", nil
}

func generateMarkdown(g Guide) (string, error) {
    var sb strings.Builder
    sb.WriteString("# " + g.TitleEN + "\n\n")
    sb.WriteString(g.BodyEN + "\n\n")
    sb.WriteString("---\n\n")
    sb.WriteString("# " + g.TitleCN + "\n\n")
    sb.WriteString(g.BodyCN + "\n")
    return sb.String(), nil
}

func main() {
    if len(os.Args) < 2 {
        fmt.Fprintln(os.Stderr, "usage: configguide <input.json>")
        os.Exit(1)
    }
    inputPath := os.Args[1]
    f, err := os.Open(inputPath)
    if err != nil {
        fmt.Fprintf(os.Stderr, "failed to open input: %v\n", err)
        os.Exit(1)
    }
    defer f.Close()

    guides, err := loadGuide(bufio.NewReader(f))
    if err != nil {
        fmt.Fprintf(os.Stderr, "failed to parse JSON: %v\n", err)
        os.Exit(1)
    }

    for i, g := range guides {
        // If Chinese fields are empty, generate them via deterministic mock translation.
        if strings.TrimSpace(g.TitleCN) == "" {
            g.TitleCN, err = translateENtoCN(g.TitleEN)
            if err != nil {
                fmt.Fprintf(os.Stderr, "translation error: %v\n", err)
                os.Exit(1)
            }
        }
        if strings.TrimSpace(g.BodyCN) == "" {
            g.BodyCN, err = translateENtoCN(g.BodyEN)
            if err != nil {
                fmt.Fprintf(os.Stderr, "translation error: %v\n", err)
                os.Exit(1)
            }
        }
        md, err := generateMarkdown(g)
        if err != nil {
            fmt.Fprintf(os.Stderr, "markdown generation error: %v\n", err)
            os.Exit(1)
        }
        outPath := fmt.Sprintf("guide_%d.md", i+1)
        if err := os.WriteFile(outPath, []byte(md), 0o644); err != nil {
            fmt.Fprintf(os.Stderr, "write error: %v\n", err)
            os.Exit(1)
        }
        fmt.Printf("generated %s\n", outPath)
    }
}
