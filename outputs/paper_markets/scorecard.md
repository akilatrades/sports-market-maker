# Model-free "no" seller paper tests (other markets)

One $500 paper bankroll per series; rule in kalshi/paper_markets.py. Series marked +model use the NFL model as veto (markets/nfl/paper.py).

| Series | Orders | Open | Fill rate | Fills settled | ¢/contract | t | Bankroll |
|---|---:|---:|---:|---:|---:|---:|---:|
| KXITFMATCH | 3875 | 36 | 70% | 2697 | -0.83 | -2.24 | $189.82 |
| KXNASCARRACE | 295 | 0 | 72% | 213 | -0.22 | -0.45 | $499.77 |
| KXLIGAMXSPREAD | 352 | 0 | 57% | 201 | -3.86 | -0.96 | $457.92 |
| KXLALIGASPREAD | 294 | 5 | 47% | 135 | -3.82 | -0.82 | $455.35 |
| KXNFLANYTD | 0 | 0 |  | 0 |  |  | $500.00 |
| KXNFLRECYDS | 1996 | 37 | 57% | 1115 | -6.42 | -2.93 | $91.24 |
| KXCLUBFBTTS | 0 | 0 |  | 0 |  |  | $500.00 |
| KXUCLCORNERS | 192 | 0 | 49% | 94 | 3.9 | 0.49 | $558.41 |
| KXUFCMOF | 353 | 0 | 43% | 152 | -1.21 | -0.55 | $465.39 |
| KXNBAFTM | 0 | 0 |  | 0 |  |  | $500.00 |
| KXNCAAMENTION | 0 | 0 |  | 0 |  |  | $500.00 |
| KXNCAAMB1HSPREAD | 1474 | 68 | 20% | 275 | -4.51 | -1.22 | $374.79 |
| KXNBA3D | 707 | 17 | 47% | 327 | 2.46 | 1.77 | $557.59 |
| KXNASCARTOP10 | 367 | 0 | 73% | 268 | 2.8 | 1.82 | $470.28 |
| KXNFLANYTD+model | 0 | 0 |  | 0 |  |  | $500.00 |
| KXNFLRECYDS+model | 1623 | 35 | 49% | 780 | -4.71 | -1.66 | $199.17 |
| KXITFMATCH+no30 | 3134 | 30 | 72% | 2249 | -1.05 | -1.69 | $285.28 |
