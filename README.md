# paper-similarity-graph

A Claude Code plugin with one skill, **paper-similarity-graph**. Give it one paper (an
arXiv link, DOI or title) and it draws a map of the papers most *similar* to it, in the
style of [Connected Papers](https://www.connectedpapers.com), as an interactive
single-file HTML page.

논문 한 편을 주면 비슷한 논문들의 지도를 그려 주는 Claude Code 플러그인입니다.
한국어 안내는 [GUIDE.ko.md](GUIDE.ko.md)에 있습니다.

![Similarity map around OpenVLA](docs/example-openvla.png)

Similar does not mean "cites". Two papers are linked when later papers cite both of them
(co-citation) or when they cite the same earlier papers (bibliographic coupling). That is
why the map also finds close papers that never cite the seed. On top of that, a small
model (Claude Haiku) reads each candidate's full paper, writes a short card, and scores
how close it is to the seed. The two scores are blended.

New here? Read the step-by-step guide: [English](GUIDE.md) · [한국어](GUIDE.ko.md)

Or let your coding agent do it. Paste this into Claude Code:

```
Follow https://github.com/K2YOUNG/paper-similarity-graph-plugin/blob/main/GUIDE.md to install and set up the paper-similarity-graph plugin for me. Run the commands yourself, and stop and tell me whenever I need to do something.
```

## Install

```
claude plugin marketplace add K2YOUNG/paper-similarity-graph-plugin
claude plugin install paper-similarity-graph@paper-similarity-graph
```

Restart Claude Code, then say something like *"make a connected papers graph for
https://arxiv.org/abs/2406.09246"*, or run `/paper-similarity-graph:paper-similarity-graph <paper>`.

**All my plugins in one install:** `claude plugin marketplace add K2YOUNG/k2young-skills` and then `claude plugin install all@k2young`. One update keeps them all current ([K2YOUNG/k2young-skills](https://github.com/K2YOUNG/k2young-skills)).

제 플러그인 전체를 한 번에 설치하려면 [K2YOUNG/k2young-skills](https://github.com/K2YOUNG/k2young-skills)를 보세요.

## Requirements

- **Claude Code**, logged in, with the `claude` command on `PATH` (the skill uses it to
  call Haiku with your own login; no Anthropic API key needed).
- **Python 3.8+**. The script uses the standard library only.
- Optional: `pdftotext` (poppler) to read papers that only exist as PDFs.
- Optional but recommended: a free **OpenAlex API key**. Other free keys (Semantic
  Scholar, CORE, Elsevier) add coverage. See the guide, step 3.

## What you get

- A force-directed graph: circle size = citations, colour = year or cluster, shaded areas
  = clusters that Claude names.
- A guide panel: a two-line story of where the seed comes from and what grew after it,
  the clusters, and a suggested reading order.
- For each paper: why it is similar (the model's one-line reason and score), a paper card
  (problem, approach, setting, evaluation), abstract, links (PDF, arXiv, DOI, Google
  Scholar …), its nearest neighbours.
- Prior works (foundations many graph papers cite) and derivative works (later papers that
  cite many graph papers).
- Filters, saved papers, BibTeX / CSV / SVG export, light and dark themes.

## Cost and time

A first build takes about 4–7 minutes and about $0.2–0.8 of Haiku usage through your
Claude Code login (on a subscription plan it counts toward your usage). Every API answer
and model call is cached, so rebuilding the same map takes seconds and costs nothing.
`--no-read` skips the model entirely (30–90 seconds, citation similarity only).

## Coverage depends on the field

AI, ML and physics papers are nearly all on arXiv, so about 93% are read in full. Fields
dominated by paywalled publishers read much less: in a structural-engineering test, 19%
were read in full, 46% from the abstract and 35% from the title only. The map labels each
paper's source.

## Privacy

- API keys stay on your machine (environment variables or `~/.config/simgraph/keys`).
- Paper identifiers and titles go to OpenAlex, Semantic Scholar, arXiv, Crossref and CORE.
  Paper text goes to Claude through your own login. Nothing about you is sent; the
  User-Agent is a generic `paper-similarity-graph-skill/1.0`.
- Downloads are cached in `~/.cache/simgraph`. Delete that folder any time.

## Layout

```
.claude-plugin/          plugin.json, marketplace.json
skills/paper-similarity-graph/
  SKILL.md               instructions Claude follows
  scripts/simgraph.py    build + render (standard library only)
  assets/template.html   the map page
  evals/                 three test cases with graders (skill-creator / claude plugin eval)
GUIDE.md, GUIDE.ko.md    step-by-step guides
```

## License

MIT
