# Model-free "no" seller paper tests (other markets)

One $500 paper bankroll per series; rule in kalshi/paper_markets.py. Series marked +model use the NFL model as veto (markets/nfl/paper.py).

| Series | Orders | Open | Fill rate | Fills settled | ¢/contract | t | Bankroll |
|---|---:|---:|---:|---:|---:|---:|---:|
| KXITFMATCH | 3771 | 27 | 71% | 2647 | -0.93 | -2.48 | $172.69 |
| KXNASCARRACE | 295 | 0 | 72% | 213 | -0.22 | -0.45 | $499.77 |
| KXLIGAMXSPREAD | 352 | 0 | 57% | 201 | -3.86 | -0.96 | $457.92 |
| KXLALIGASPREAD | 269 | 0 | 47% | 126 | -2.12 | -0.44 | $471.01 |
| KXNFLANYTD | 0 | 0 |  | 0 |  |  | $500.00 |
| KXNFLRECYDS | 1934 | 37 | 58% | 1101 | -6.04 | -2.77 | $98.49 |
| KXCLUBFBTTS | 0 | 0 |  | 0 |  |  | $500.00 |
| KXUCLCORNERS | 192 | 0 | 49% | 94 | 3.9 | 0.49 | $558.41 |
| KXUFCMOF | 353 | 0 | 43% | 152 | -1.21 | -0.55 | $465.39 |
| KXNBAFTM | 0 | 0 |  | 0 |  |  | $500.00 |
| KXNCAAMENTION | 0 | 0 |  | 0 |  |  | $500.00 |
| KXNCAAMB1HSPREAD | 1259 | 0 | 20% | 254 | -6.13 | -1.66 | $349.22 |
| KXNBA3D | 634 | 13 | 50% | 308 | 2.82 | 2.02 | $559.58 |
| KXNASCARTOP10 | 367 | 0 | 73% | 268 | 2.8 | 1.82 | $470.28 |
| KXNFLANYTD+model | 0 | 0 |  | 0 |  |  | $500.00 |
| KXNFLRECYDS+model | 1566 | 36 | 50% | 770 | -4.77 | -1.66 | $201.67 |
| KXITFMATCH+no30 | 3060 | 25 | 73% | 2211 | -1.08 | -1.74 | $278.59 |
