# M10t model comparison on 60 human-reviewed evaluation rows

| | base | finetuned | hosted |
|---|---|---|---|
| Valid JSON (first reply) | 0.883 | 1.0 | 1.0 |
| Valid M10 reply (first reply) | 0.867 | 1.0 | 0.667 |
| Valid after M10's retries | 0.867 | 1.0 | 0.75 |
| Cited ids that were supplied | 0.979 | 1.0 | 1.0 |
| MAE vs human score | 2.115 | 1.4 | 0.944 |
| Within one point | 0.308 | 0.567 | 0.778 |
| Mean score (human: 2.00) | 2.94 | 1.5 | 2.03 |
| Seconds per score (mean) | 93.13 | 84.08 | 7.64 |
| Seconds per score (p95) | 165.281 | 98.125 | 13.672 |
| Cost per score (USD) | 0.0 | 0.0 | 0.0 |

Evaluation file SHA-256 `6585630eaeec`; compare_models@1.
- **base**: openai `http://localhost:8083`, revision `d7efb072e7724d25048a4fda0a3e10b04bdef5d06b1403a1c93bd9f1240a63c8`
- **finetuned**: openai `http://localhost:8082`, revision `8b914dd8d70dd65da39b548fa3ea453277602a93ba5b1f3b95f4fc2921e6ee39`
- **hosted**: m5 `http://localhost:18080`, revision `M5 chain gemini-flash-lite-latest > gemini-3.5-flash-lite > gemini-3.1-flash-lite, 2026-12-06`

**On the 39 rows every model scored validly:** MAE base 2.205, finetuned 1.487, hosted 1.0; within one point base 0.308, finetuned 0.538, hosted 0.744.

## MAE by dimension

| Dimension | rows | base | finetuned | hosted |
|---|---|---|---|---|
| competition | 10 | 2.1 | 2.4 | 1.312 |
| demand_pain | 10 | 3.25 | 1.0 | 0.889 |
| differentiation | 10 | 2.556 | 1.4 | 0.714 |
| feasibility | 10 | 1.571 | 0.8 | 0.688 |
| learning | 10 | 1.0 | 1.0 | 1.083 |
| risk | 10 | 2.222 | 1.8 | 1.0 |

## Where fine-tuning did not help (row 13, competition)

Idea: Ultra
Practical, general-purpose robots for repetitive industrial tasks

- Human score: 2
- Base: 2: Several strong direct competitors exist; their reach or quality leaves only a narrow opening. The evidence shows that there are multiple direct competitors in the market, and the gap between them and the target segment is small or unverified. The features of Ultra are not as advanced as the competitors, and the target segment is not as underserved as the competitors. However, the evidence also shows that there are few credible direct competitors for the same core job and target users, and the gap between Ultra and the competitors is not large.
- Fine-tuned: 0: The provided evidence contains no direct competitors for ultra-practical general-purpose robots for repetitive industrial tasks.
