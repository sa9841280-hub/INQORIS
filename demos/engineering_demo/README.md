# Engineering optimization demonstration

Deterministic constrained optimization solved with the universal core.

Problem: minimize (x1-1)^2+(x2-2)^2 subject to x1^2+x2^2<=5, x1+x2<=3,
bounds [-2,2]. Reference optimum (1,2), objective 0.

Run:

```bash
cd INQORIS/demos/engineering_demo
python run.py
```

Outputs: `out/results.json`, `out/report.md`. Synthetic problem only; no real
engineering data or industrial validation is claimed.