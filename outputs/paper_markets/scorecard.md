# Model-free "no" seller paper tests (other markets)

One $500 paper bankroll per series; rule in kalshi/paper_markets.py. Series marked +model use the NFL model as veto (markets/nfl/paper.py).

| Series | Orders | Open | Fill rate | Fills settled | ¢/contract | t | Bankroll |
|---|---:|---:|---:|---:|---:|---:|---:|
| KXITFMATCH | 3883 | 17 | 70% | 2719 | -0.81 | -2.19 | $176.91 |
| KXNASCARRACE | 295 | 0 | 72% | 213 | -0.22 | -0.45 | $499.77 |
| KXLIGAMXSPREAD | 352 | 0 | 57% | 201 | -3.86 | -0.96 | $457.92 |
| KXLALIGASPREAD | 310 | 16 | 48% | 140 | -3.74 | -0.83 | $452.82 |
| KXNFLANYTD | 0 | 0 |  | 0 |  |  | $500.00 |
| KXNFLRECYDS | 2034 | 38 | 57% | 1142 | -6.53 | -3.05 | $87.50 |
| KXCLUBFBTTS | 0 | 0 |  | 0 |  |  | $500.00 |
| KXUCLCORNERS | 192 | 0 | 49% | 94 | 3.9 | 0.49 | $558.41 |
| KXUFCMOF | 353 | 0 | 43% | 152 | -1.21 | -0.55 | $465.39 |
| KXNBAFTM | 0 | 0 |  | 0 |  |  | $500.00 |
| KXNCAAMENTION | 0 | 0 |  | 0 |  |  | $500.00 |
| KXNCAAMB1HSPREAD | 1499 | 25 | 19% | 281 | -4.5 | -1.24 | $373.49 |
| KXNBA3D | 707 | 4 | 47% | 332 | 2.63 | 1.91 | $562.19 |
| KXNASCARTOP10 | 367 | 0 | 73% | 268 | 2.8 | 1.82 | $470.28 |
| KXNFLANYTD+model | 0 | 0 |  | 0 |  |  | $500.00 |
| KXNFLRECYDS+model | 1659 | 36 | 50% | 805 | -4.98 | -1.81 | $187.50 |
| KXITFMATCH+no30 | 3139 | 18 | 72% | 2262 | -0.96 | -1.56 | $289.64 |
