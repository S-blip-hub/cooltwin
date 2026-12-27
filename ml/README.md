# Machine-learning surrogate

`surrogate.py` learns from 5,000 simulated rooms (45,000 physics runs on real Kharagpur weather, April–May 2024) how much overheating each cooling package removes, so a whole hostel can be screened in milliseconds.

```bash
pip install -r requirements-ai.txt
python ml/surrogate.py --rooms 5000     # writes outputs/ml/metrics.json
```

Held-out result on 1,000 rooms: mean error 0.43 percentage points, R² 0.983–0.994 across the seven options, and the best-value fix picked correctly for 97.4 % of rooms (always guessing the commonest fix: 49.4 %). About 0.14 ms a room against 22 ms for the physics engine on two CPU cores.

It imitates the physics engine; it has not been trained on measured rooms.
