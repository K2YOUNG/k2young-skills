---
name: paper-similarity-graph
description: Build a Connected-Papers-style similarity graph around one seed paper. Papers are linked by co-citation and bibliographic coupling (shared citers and shared references), not by direct citation, so related work that never cites the seed still shows up. A small model (Haiku) also reads each candidate's full paper and scores text similarity, which is blended in. Data comes from OpenAlex (citations, semantic search, related works), with Semantic Scholar as a fallback where OpenAlex is thin, plus arXiv, Crossref and CORE (free API keys optional). The graph is clustered automatically and Claude names the clusters. Outputs an interactive single-file HTML map like Connected Papers (force-directed graph, year-colored nodes, prior and derivative works, filters, saved papers, BibTeX/CSV export, light/dark theme, a reading guide) and publishes it as an artifact. Use this whenever the user wants a "connected papers" graph, a map of papers similar to or related to a given paper, "what else is like this paper", the neighborhood or landscape around a paper, prior and derivative works, or a visual literature map from one paper, given as an arXiv link, DOI, OpenAlex/Semantic Scholar link or title, even if they don't say "graph". For an explicit cites/cited-by citation tree on a timeline, prefer a dedicated citation-tree skill if one is installed.
argument-hint: <arXiv link | DOI | title> [size N] [focus: ...] [exclude: ...]
---

# Paper Similarity Graph

Connected Papers draws the papers most *similar* to a seed paper. It is not a citation tree. Two papers count as similar when the same later papers cite both (co-citation) or when they cite the same earlier papers (bibliographic coupling). This skill rebuilds that idea from open data in about a minute:

1. `simgraph.py build` resolves the seed, gathers a local corpus, scores citation similarity, has a small model read the strongest candidates in full and score text similarity, keeps the top N by the blend, detects communities and computes a layout.
2. Claude reads one compact `nodes.tsv` and writes `clusters.txt`: names, a two-line story, a reading order.
3. `simgraph.py render` writes `similarity-map.html`, which you publish.

Steps 1 and 3 are deterministic. Step 2 is the only place where your judgment goes in, so keep it to one read and one write.

## Arguments

- The first arXiv link or id, DOI, OpenAlex id (`W…`), Semantic Scholar link, or quoted title is the seed.
- **Default graph = every paper that passes.** The model reads the top `--read` candidates (default 100) and scores each against the seed; every one scoring at least `--min-text` (default 0.4, the rubric's "same research area: shares a key component, dataset, benchmark or setting") goes in, with no size limit. The graph size therefore follows the field: a narrow topic gives a small map, a busy one a large map. With `--no-read` (or no `claude` CLI) the graph falls back to the top 40 by citation similarity.
- `size N` / `--size N`: a cap, only when the user asks for one ("keep it to 30"). `--min-text 0.7` keeps only "same problem" papers; `--min-text 0 --size N` restores a plain top-N.
- "As many as possible" / "include very recent papers": raise `--read` (e.g. 300) so more candidates get a chance to pass, and use `--s2 merge` for recent seeds. Graph-pair scoring grows with the square of the graph size: about 100 papers cost $1–2 of Haiku and 10–15 minutes on a first run.
- `focus: …` / `--focus "…"`: the angle the user cares about, as **positive terms only**. It is matched as words against each candidate's title and abstract and reweights the ranking strongly. Negative wording backfires: "not general VLA models" would *favor* titles containing "general".
- `exclude: …` / `--exclude "a, b"`: comma-separated phrases. Candidates whose **title** contains one are removed before the size cut, so the map still reaches N. Turn every "not X" or "leave out X" in the request into exclude phrases, including the common title words for X. For "not general VLA models", for example, use `--exclude "vision-language-action, VLA, robotics transformer"`.

If no paper was given, ask for one. Otherwise run without further questions.

## Prerequisites

- Python 3.8+ (standard library only).
- **`OPENALEX_API_KEY` (free at openalex.org), strongly recommended.** OpenAlex meters usage in dollars per day: $0.10/day without a key, shared by everyone on the same IP (about 1,000 list requests), and $1/day with a free key (about 10,000). Both reset at 00:00 UTC. Paging past the first page of results needs a key. A fresh build uses about 30–45 requests, and cached reruns use almost none. When the budget runs out, the build stops with `STOPPED: OpenAlex rate limit…`. Tell the user to set the key or wait for the reset; do not retry in a loop.
- Optional: `S2_API_KEY` makes Semantic Scholar reliable (extra seed references and citers, recommendations as candidates, references for preprints OpenAlex has none for, open-access PDF links, TLDRs). Without it S2 usually answers 429 and the build skips it after two tries. By default S2 is a **fallback**: it is asked only where OpenAlex is thin (fewer than 25 seed references, 50 citers or 20 extra candidates), plus for references of candidates that OpenAlex, arXiv and Crossref have none for. On the OpenVLA test, merging S2 everywhere (`--s2 merge`) did not improve the graph (mean text similarity 0.60 vs 0.63 without it) and doubled build time through 429 back-offs. Use `--s2 merge` for very new seeds; `--s2 off` skips it.
- **Text similarity uses the `claude` CLI** (the user's Claude Code login, no API key) to call `claude-haiku-5-5`. A default build reads about 100 papers and scores about 800 pairs: roughly $0.6–0.8 and 4–7 extra minutes on a first run. Model calls are cached forever by content, so reruns cost nothing. If `claude` is not on PATH, the build notes it and falls back to citations only. `--no-read` turns reading off.
- Optional: `ELSEVIER_API_KEY` (free at dev.elsevier.com). For Elsevier DOIs the build asks the Article Retrieval API. On a subscribing campus network (entitlement is by IP; proxies are not supported) it returns full text, which matters for Elsevier-heavy fields such as civil engineering; elsewhere it usually returns only the abstract, which still fills the gap OpenAlex leaves for Elsevier. Full text is used only to write the model's own paper cards; never quote it at length in the map or the report (Elsevier's TDM licence caps snippets at 200 characters and forbids redistribution).
- Keys are read from the environment, or else from `~/.config/simgraph/keys` (lines like `export OPENALEX_API_KEY=...`; override the path with `SIMGRAPH_KEYS`). Never ask the user to paste a key into the chat, and never print one.

`SG` = `scripts/simgraph.py` inside this skill's base directory (the path shown when the skill loads; for a plugin install it is under `~/.claude/plugins/`). Use the absolute path.

## 1. Build

```bash
python3 SG build <seed> [--min-text 0.4] [--size N] [--focus "..."] [--exclude "..."] --out <DIR>
```

Pick `DIR` as `./simgraph-<short-name>` in the current project, or the session scratchpad when there is no project. A first run takes about 4–7 minutes with reading (30–90 s with `--no-read`). Run it in the background and wait for the completion notice; it prints progress lines to stderr. Network calls time out after 60 s and are retried, so the build won't hang silently. Reruns hit the 7-day cache in `~/.cache/simgraph` and take seconds. The command prints the path to `DIR/nodes.tsv` and logs request counts and notes on stderr. Keep those notes for the final report.

What it does, so you can explain results:
- **Seed references**: OpenAlex for every OpenAlex record of the seed (preprint and published versions are merged), plus Semantic Scholar references when S2 answers, plus the arXiv HTML bibliography when the seed is on arXiv and fewer than 25 references were found.
- **Local corpus**: up to `--citers` works citing the seed (half most-cited, half most-recent, plus the next most-cited half through a citation-count filter, which catches well-known follow-ups that are neither top-cited nor new), works citing the seed's references, and their reference lists.
- **Similarity**: each paper is represented as the set {its references} ∪ {corpus works citing it} ∪ {itself}, and pairs are scored by weighted cosine. Shared references measure coupling, shared citers measure co-citation, and the self element gives a direct citation a small bonus. References are weighted by rarity (IDF), so a reference everyone cites, such as the PDB or Adam, says little. The weights are rescaled so an average shared reference counts about the same as one shared citer, which keeps coupling from drowning out co-citation. Cosine normalization keeps hubs such as ResNet or GPT-4 from dominating. A mild topical factor (title words shared with the seed's title and abstract) sinks off-topic hubs such as software tools.
- **Extra candidates**: OpenAlex semantic search on the seed's title and abstract (50), OpenAlex `related_works`, and Semantic Scholar recommendations (100, when S2 answers). These catch close papers with few citation links yet, such as very recent ones.
- **Reference backfill**: candidates with no reference list in OpenAlex (common for preprints) get one from Semantic Scholar, the arXiv HTML bibliography, or Crossref, so coupling can see them.
- **Reading**: the top `--read` candidates (default 100; about a third of the slots go to the extra candidates) are fetched as full text: arXiv HTML, else an arXiv, Semantic Scholar or OpenAlex open-access PDF through `pdftotext`, else CORE (with `CORE_API_KEY`; repository full text, at most 60 lookups per build because CORE allows about 150 requests per window), else the abstract (OpenAlex, else Semantic Scholar's abstract or TLDR), else the title alone, labelled "title only". Haiku writes a paper card for each (problem, approach, setting, evaluation, kind, key terms). It then scores every candidate against the seed card, and every pair of graph papers, 0–100 with a one-line reason. The final score is `(1 − w) × citation similarity (normalized) + w × text similarity` with `w = --text-weight` (default 0.5). Edges use the same blend. Unread candidates rank below every read one.
- **Graph**: every read candidate scoring at least `--min-text` against the seed (or the top N with `--size`), ordered by the blend. Each node keeps its 4 strongest edges, then Louvain finds communities and Fruchterman-Reingold computes the layout.
- **Prior works**: papers cited by many graph papers but not in the graph (foundations). **Derivative works**: corpus papers that cite many graph papers (surveys, follow-ups).

`--citers N` samples about N citing works per query (most-cited half plus most-recent half, plus the mid slice). On OpenVLA (5,406 citers), `--citers 1000` sampled 1,198 citers yet changed only 3 of 40 papers, so the default is usually enough. The default of 400 needs one page per sort order. Values above 400 page deeper and may need `OPENALEX_API_KEY`; without one the build keeps whatever it got and notes it.

If Semantic Scholar is rate-limited (common without `S2_API_KEY`), the build gives up after two tries and notes it. The graph is still complete from OpenAlex.

## 2. Cluster pass (one read, one write)

Read `DIR/nodes.tsv` once. It contains the seed abstract, then papers grouped by Louvain community, then prior works `aK` and derivative works `dK`. Each paper row has:
- `pK`, auto group, year, citations, similarity to seed (the blend), **text_sim** (the model's 0–1 score from the full paper, `-` if not read), degree;
- **relation**: `cites seed`, `cited by seed`, `both`, or `none`. `none` means similar, with no citation found either way;
- **topic**: the share of title words found in the seed's text. A value near 0 is usually a generic tool or hub;
- `title | summary`. The summary is the model's one-line paper card when the paper was read, and ends with `(via semantic search)`, `(via OpenAlex related)` or `(via S2 recommended)` when the paper came from outside the citation graph. Write `DIR/clusters.txt`:

```
message: One or two plain sentences: what the seed does and where it sits in this neighborhood.
narrative: Where the seed comes from, citing papers as [p6] and [a2].
narrative: What grew around it or after it, e.g. [p1] and [p10].
## generalist | Generalist robot policies | One sentence on what unites them.
p0 p3 p6 p7 p13
## tokens | Action tokenization and reasoning VLAs | ...
p10 p11 p15 p18
drop: p25
name: p0=OpenVLA; p1=π0; p3=RT-2; a2=CLIP
note: p17=Generative-modeling method, pulled in by π0-style policies.
read: p6 p3 p7 p0 p1 p10
```

Guidelines:
- **Start from the auto groups.** They reflect the citation structure, so rename them rather than invent new ones. Merge two groups or move a paper only when the titles clearly say so. Use 3 to 8 clusters. Put `p0` in the cluster it belongs to.
- **`name:`** gives short labels to well-known papers and to `p0`. Otherwise nodes are labeled "first-author-surname year", which is unhelpful for team-authored papers ("Team 2024", "Intelligence 2025"), so name those.
- **`drop:`** only for clear noise: tools, datasets or general-purpose models that no reader would call related work. Low `topic` values point to them. Similarity already filtered the graph, so drop sparingly. Never drop `p0`. If you would drop more than about a fifth of the graph, or the drops follow a pattern the user asked for ("not X"), rebuild instead with `--exclude` (cached reruns take seconds). That way the map keeps its size.
- **`read:`** 5 to 8 papers in a sensible reading order: foundations first, then the seed, then the most important follow-ups.
- Do not fetch anything else or re-read files. The table already holds everything the guide needs.

## 3. Render and publish

```bash
python3 SG render DIR
```

This writes `DIR/similarity-map.html`, a single file with no external assets. Render recomputes the layout from your final clusters, so each cluster sits together on the map. Publish it as an artifact if an artifact publishing tool is available (for example `mcp__claude-artifacts__publish_files` with the file as `index.html`, title "Similar papers: <short seed name>", icon `graph`). Otherwise give the absolute file path.

What the reader gets, so you can point to it in the report:
- Graph: size = citations, fill = year (or cluster), ring and shaded area = cluster, cluster names on the map. Hover shows a paper's neighbours; drag moves a paper; zoom, pan, fit.
- Left panel: Guide (your message, narrative, clusters, reading order, unlinked papers), Papers, Prior, Derivative, Saved, About (method and coverage). The lists sort by cluster, similarity, year, citations or links, and filter by text, year range, "no citation link" and "has PDF"; filtered-out papers fade on the map.
- Clicking a prior or derivative work highlights the graph papers that cite it or that it cites.
- Detail panel: "Why similar" (the model's reason and text score), the paper card, abstract, TLDR, your note, links (PDF, arXiv, alphaXiv, DOI, OpenAlex, Semantic Scholar, Google Scholar), most similar papers, Save, Copy BibTeX, and "Graph for this paper", which copies a request to paste back to Claude.
- Export menu: BibTeX for all or saved papers, CSV, SVG image. Theme: System (default), Light, Dark. `?theme=light` or `?theme=dark` in the URL forces one.

## Report

Keep it short:
- The link or path.
- The cluster names with one representative paper each.
- 2 or 3 papers that are close to the seed **without** citing it or being cited by it, taken from rows whose relation is `none`. These are what a similarity graph finds and a citation tree misses. `none` means no link was found in OpenAlex. OpenAlex reference lists can be incomplete, so a famous follow-up marked `none` deserves a hedge. Don't recompute relations from the cache: the column already carries them.
- Data coverage: the seed reference count and which sources contributed, the citers sampled out of the total, extra candidates and backfills, how many papers the model read in full vs abstract only, the model cost (from the log), any skipped source, and the runtime.

## Limits worth telling the user when relevant

- Coverage of full text depends on the field. ML and physics papers are almost all on arXiv (about 93% read in full). Fields dominated by Elsevier and other paywalled publishers, such as civil engineering, are not: in a structural-engineering test 19% were read in full, 46% from abstracts (OpenAlex cannot show Elsevier abstracts, so most came from Semantic Scholar) and 35% from the title only. The map labels each paper's source; say so in the report when many papers are abstract- or title-only.
- Text scores come from a small model reading a card, so they can be off, and calls in different batches are not perfectly calibrated with each other. The blend with citation similarity keeps one bad score from dominating. Paywalled papers are read from the abstract only.

- OpenAlex sometimes splits one paper into several records, or lists no references for a preprint. The build merges versions by title and backfills from arXiv, but an odd duplicate can survive. Point it out rather than hiding it.
- For papers with tens of thousands of citers, co-citation is computed from a sample (most-cited plus most-recent), so the newest niche follow-ups can be missed. Raise `--citers` (up to about 1000, ideally with `OPENALEX_API_KEY`) for heavily cited seeds.
- Relations come from OpenAlex reference lists, which are sometimes incomplete for recent preprints. Treat `none` as "no link found", not proof.
- Very new papers (weeks old) have few citers, so the graph leans on bibliographic coupling. That is expected, and the map is still useful.
