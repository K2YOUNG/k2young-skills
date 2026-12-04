# paper-similarity-graph: step-by-step guide

This guide takes you from nothing to your first similarity map. Each step says what to run
and what you should see. If you are a coding agent following this guide for someone, run
the commands yourself and stop whenever a step says **(you)**: those are for the person.

## 1. Check what you need

```sh
claude --version      # Claude Code, logged in
python3 --version     # 3.8 or newer
pdftotext -v          # optional: reads papers that exist only as PDFs
```

- `claude` must be on `PATH`. The skill calls it to run Claude Haiku with your own Claude
  Code login, so you need no Anthropic API key. Without it, maps still work but use
  citation similarity only.
- No `pdftotext`? It comes with poppler (`brew install poppler` on macOS,
  `sudo apt install poppler-utils` on Debian/Ubuntu). **(you)** Install it if you want;
  without it, papers that exist only as PDFs are read from their abstract.

## 2. Install the plugin

```sh
claude plugin marketplace add K2YOUNG/k2young-skills
claude plugin install k2young@k2young
```

This installs the k2young plugin: paper-similarity-graph and four other skills, which cost
nothing until used.

**(you)** Restart Claude Code so it loads the skill.

## 3. Add free API keys (recommended)

The skill works with no keys at all, but an OpenAlex key makes it much more reliable.
All keys are free.

| Key | Where to get it | What it changes |
|---|---|---|
| `OPENALEX_API_KEY` | https://openalex.org (sign up, then settings) | **Recommended.** Without a key, OpenAlex allows about 1,000 requests a day shared by everyone on your network; with one, about 10,000 for you. A first build uses 30–45. |
| `S2_API_KEY` | https://www.semanticscholar.org/product/api | Semantic Scholar fills gaps where OpenAlex is thin (very new papers, missing reference lists). Without a key it is usually rate-limited and skipped. |
| `CORE_API_KEY` | https://core.ac.uk/services/api | Full text from university repositories, for papers that are not on arXiv. |
| `ELSEVIER_API_KEY` | https://dev.elsevier.com | Abstracts for Elsevier papers; full text only on a subscribing campus network. Useful in fields like engineering, not needed for AI/CS. |

**(you)** Put the keys in a file only you can read. Open `~/.config/simgraph/keys` in your
editor (create the folder if needed) and add one line per key:

```sh
export OPENALEX_API_KEY=your-key-here
export S2_API_KEY=your-key-here
```

Then make it private:

```sh
chmod 600 ~/.config/simgraph/keys
```

Environment variables with the same names also work and take precedence. Never paste a
key into the Claude chat; the skill never asks for one and never prints one.

## 4. Make your first map

In Claude Code, ask in your own words, for example:

- "Make a connected papers graph for https://arxiv.org/abs/2406.09246"
- "Map the literature around this paper: https://doi.org/10.1038/s41586-021-03819-2"
- "What else is like *Code as Policies*? Keep it to 30 papers, focus on code generation
  for robot control, not general VLA models."

What happens:

1. **Build** (4–7 minutes the first time). The script finds the seed paper, collects
   papers that cite it and papers it cites, scores citation similarity, then has Haiku
   read about 100 candidates and score how close each is to the seed. Every candidate
   scoring at least 0.4 (same research area) goes into the map; there is no fixed size.
2. **Clusters.** Claude reads one summary table and names the groups, writes a two-line
   story and picks a reading order.
3. **Render.** The script writes `similarity-map.html`. If your Claude client can publish
   artifacts, you get a link; otherwise you get the file path. Open it in any browser.

Claude ends with a short report: the clusters, two or three close papers that do not cite
the seed (the ones a citation tree would miss), how much was read in full, and the cost.

## 5. Shape the map

Say these in your request, or pass them as flags:

| Ask for | Flag | Effect |
|---|---|---|
| "keep it to 30 papers" | `--size 30` | Caps the graph. By default there is no cap: every paper the model read and scored at least 0.4 against the seed (same research area) is kept, so the map is as big as the field. |
| "focus on code generation" | `--focus "code generation"` | Re-ranks toward these words. Use positive terms only. |
| "not general VLA models" | `--exclude "VLA, vision-language-action"` | Drops candidates whose title contains a phrase; the map still reaches its size. |
| "as many as possible" | `--read 300` | Lets the model read more candidates, so more can pass. Costs more (a few dollars, 15–25 min). |
| "only the closest papers" | `--min-text 0.7` | Keeps only papers on the same problem. |
| "quick, no model" | `--no-read` | Citation similarity only, 30–90 seconds, no model cost. |
| more text weight | `--text-weight 0.7` | Share of the model's score in the blend (default 0.5). |
| a very new paper | `--s2 merge` | Uses Semantic Scholar everywhere, not just where OpenAlex is thin. |
| a heavily cited seed | `--citers 1000` | Samples more citing papers (needs the OpenAlex key). |

Rebuilding with different options is fast because everything already fetched is cached.

## 6. Read the map

- **Graph.** Papers close together and joined by a line are similar. A line does not mean
  one cites the other. Size = citations, fill = year (or cluster). Hover a paper to see
  its neighbours, drag to move, scroll to zoom.
- **Left panel.** Guide (story, clusters, reading order), Papers, Prior (foundations),
  Derivative (later work, surveys), Saved, About (method and data coverage). Lists sort
  and filter by text, year, "no citation link" and "has PDF".
- **Click a paper.** "Why similar" shows the model's reason and score and whether it read
  the full paper, the abstract or only the title. Below are the paper card, abstract,
  links, nearest papers, Save and Copy BibTeX. "Graph for this paper" copies a request you
  can paste back to Claude to map that paper next.
- **Export** (top right): BibTeX for all or saved papers, CSV, or an SVG image.

## 7. Use the script without the skill (optional)

```sh
SG=$(ls -d ~/.claude/plugins/cache/k2young/k2young/*/skills/paper-similarity-graph/scripts/simgraph.py | tail -1)
python3 "$SG" build 2406.09246 --out ./simgraph-openvla
python3 "$SG" render ./simgraph-openvla
```

Without a `clusters.txt` written by Claude, groups are left unnamed. `python3 "$SG" build -h`
lists every option.

## Troubleshooting

| You see | What to do |
|---|---|
| `STOPPED: OpenAlex rate limit…` | The daily OpenAlex budget ran out. Add `OPENALEX_API_KEY` (step 3) or wait until 00:00 UTC. Don't retry in a loop. |
| "Semantic Scholar skipped … HTTP 429" | S2 is rate-limiting. The map is still complete from OpenAlex. A key helps, though even keyed requests are sometimes throttled. |
| "`claude` CLI not found: text similarity skipped" | `claude` is not on `PATH` for the shell the skill runs in. Fix the path, or accept a citation-only map. |
| Many papers marked "abstract only" or "title only" | Normal for paywalled fields. Add `CORE_API_KEY`, and `ELSEVIER_API_KEY` for engineering-type fields. |
| The same paper appears twice | OpenAlex sometimes keeps two records for one paper. Ask Claude to drop the duplicate. |
| No link, only a file path | Your client can't publish artifacts. Open the HTML file in a browser; it has no external dependencies. |
| Disk use | The cache lives in `~/.cache/simgraph` (entries expire after 7 days, model calls are kept). Delete the folder to reset it. |

## Cost and privacy in short

- First build about $0.2–0.8 of Haiku usage through your Claude Code login; cached
  rebuilds are free; `--no-read` is free.
- Keys stay on your machine. Paper IDs and titles go to the scholarly APIs; paper text goes
  to Claude through your login; nothing personal is sent.
- When text comes from a publisher API (Elsevier), it is used only to write the model's own
  short paper card and is never copied into the map.

## Full-text coverage by field

- AI, ML and physics papers are nearly all on arXiv, so about 93% are read in full.
- Paywalled fields read much less: in a structural-engineering test, 19% were read in
  full, 46% from the abstract and 35% from the title only. The map shows what was read for
  each paper.
