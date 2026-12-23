# Comparing two models on this repo's work

`run.py` gives two models the same 20 cases at `medium`, `high` and `xhigh` effort, the three levels upstream's Opus slugs name. That is 120 calls and takes about 90 seconds. Run it from an environment where `claude -p` works, and pass full model ids:

```bash
python3 port/eval/run.py --self-test
python3 port/eval/run.py <current-model-id> <candidate-model-id> results.json
```

- 12 cases are hand edits that upstream changes broke in October and November 2026. The model must find the passage that replaced the old one, or say that upstream deleted it. The commits that repaired the port supply the answers. For the four deleted passages, the answer is that the repair dropped the edit and the upstream file has no counterpart.
- 8 cases are prompts from `docs/guide`. The model must name the playbook the guide says they open.

Code grades every reply. A port answer passes when it overlaps the right passage and occurs once in the file, so the grade does not reward a tighter match. Cost uses list prices and counts cached input at the full input price, so cache luck does not favor either model.

## 2026-12-23: Opus 5.5 (current) against Opus 5.6 (candidate)

**Verdict: HOLD. The two are level on this work, and `port.py` has no model to switch.**

| Run | Correct, 5.5 | Correct, 5.6 | p50 / p95 seconds, 5.5 | p50 / p95 seconds, 5.6 | $ per 1,000 items, 5.5 | $ per 1,000 items, 5.6 | Seconds, 5.6 minus 5.5 (95% CI) |
|---|---|---|---|---|---|---|---|
| 1 | 59/60 | 60/60 | 8.4 / 11.8 | 1.5 / 4.2 | 20.40 | 19.91 | -4.80 (-6.03 to -3.52) |
| 2 | 59/60 | 60/60 | 2.0 / 5.9 | 1.5 / 4.4 | 20.56 | 20.26 | -0.59 (-0.94 to -0.30) |
| 3 | 60/60 | 60/60 | 1.7 / 5.4 | 1.5 / 4.3 | 20.35 | 20.14 | -0.13 (-0.38 to +0.17) |

- **Accuracy:** 178/180 against 180/180. Both 5.5 misses are the same prompt (`route-01`). The 95% interval for the difference includes zero in every run.
- **Latency:** 5.6 was never slower on average, but the gap shrank from 4.8 seconds to 0.1. In run 1 most 5.5 port calls waited about 7 extra seconds before the first token, whatever their length, and that mostly went away by run 2. It looks like a serving delay (inferred).
- **Cost:** the list prices are the same, and every interval for the difference includes zero.
- **Limit:** both models are at or near a perfect score, so these cases can catch a large regression but cannot show that 5.6 is better. With 20 distinct cases and no misses, 5.6's true miss rate could still be as high as about 16%. The cases do not cover long coding or review runs, where these skills spend most of their Opus time.

The slugs in `port.py` were search patterns for upstream's text. The port writes the alias `opus`, and Claude Code picks the version. Claude Code 2.1.357 already resolves `opus` to 5.6. Renaming the patterns to 5.6 while upstream still says 5.5 left 14 raw slugs in the skills and broke two hand edits, so `port.py` now matches any version instead.
