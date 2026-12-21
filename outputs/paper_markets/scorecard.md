# Model-free "no" seller paper tests (other markets)

One $500 paper bankroll per series; rule in kalshi/paper_markets.py. Series marked +model use the NFL model as veto (markets/nfl/paper.py).

| Series | Orders | Open | Fill rate | Fills settled | ¢/contract | t | Bankroll |
|---|---:|---:|---:|---:|---:|---:|---:|
| KXITFMATCH | 3891 | 10 | 70% | 2730 | -0.83 | -2.25 | $169.79 |
| KXNASCARRACE | 295 | 0 | 72% | 213 | -0.22 | -0.45 | $499.77 |
| KXLIGAMXSPREAD | 352 | 0 | 57% | 201 | -3.86 | -0.96 | $457.92 |
| KXLALIGASPREAD | 329 | 4 | 49% | 159 | -3.68 | -0.92 | $445.15 |
| KXNFLANYTD | 0 | 0 |  | 0 |  |  | $500.00 |
| KXNFLRECYDS | 2090 | 0 | 56% | 1180 | -6.08 | -2.86 | $89.64 |
| KXCLUBFBTTS | 0 | 0 |  | 0 |  |  | $500.00 |
| KXUCLCORNERS | 192 | 0 | 49% | 94 | 3.9 | 0.49 | $558.41 |
| KXUFCMOF | 353 | 0 | 43% | 152 | -1.21 | -0.55 | $465.39 |
| KXNBAFTM | 0 | 0 |  | 0 |  |  | $500.00 |
| KXNCAAMENTION | 0 | 0 |  | 0 |  |  | $500.00 |
| KXNCAAMB1HSPREAD | 1525 | 0 | 19% | 290 | -4.21 | -1.19 | $373.65 |
| KXNBA3D | 762 | 4 | 45% | 339 | 2.68 | 1.99 | $564.12 |
| KXNASCARTOP10 | 367 | 0 | 73% | 268 | 2.8 | 1.82 | $470.28 |
| KXNFLANYTD+model | 0 | 0 |  | 0 |  |  | $500.00 |
| KXNFLRECYDS+model | 1715 | 0 | 49% | 837 | -4.41 | -1.64 | $192.01 |
| KXITFMATCH+no30 | 3145 | 14 | 72% | 2268 | -0.95 | -1.54 | $291.83 |
