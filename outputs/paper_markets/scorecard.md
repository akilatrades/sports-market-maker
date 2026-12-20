# Model-free "no" seller paper tests (other markets)

One $500 paper bankroll per series; rule in kalshi/paper_markets.py. Series marked +model use the NFL model as veto (markets/nfl/paper.py).

| Series | Orders | Open | Fill rate | Fills settled | ¢/contract | t | Bankroll |
|---|---:|---:|---:|---:|---:|---:|---:|
| KXITFMATCH | 3891 | 19 | 70% | 2724 | -0.81 | -2.2 | $173.79 |
| KXNASCARRACE | 295 | 0 | 72% | 213 | -0.22 | -0.45 | $499.77 |
| KXLIGAMXSPREAD | 352 | 0 | 57% | 201 | -3.86 | -0.96 | $457.92 |
| KXLALIGASPREAD | 325 | 6 | 48% | 153 | -3.54 | -0.85 | $450.85 |
| KXNFLANYTD | 0 | 0 |  | 0 |  |  | $500.00 |
| KXNFLRECYDS | 2090 | 37 | 56% | 1150 | -6.42 | -3.02 | $88.21 |
| KXCLUBFBTTS | 0 | 0 |  | 0 |  |  | $500.00 |
| KXUCLCORNERS | 192 | 0 | 49% | 94 | 3.9 | 0.49 | $558.41 |
| KXUFCMOF | 353 | 0 | 43% | 152 | -1.21 | -0.55 | $465.39 |
| KXNBAFTM | 0 | 0 |  | 0 |  |  | $500.00 |
| KXNCAAMENTION | 0 | 0 |  | 0 |  |  | $500.00 |
| KXNCAAMB1HSPREAD | 1525 | 13 | 19% | 284 | -4.44 | -1.23 | $374.37 |
| KXNBA3D | 762 | 31 | 45% | 332 | 2.63 | 1.91 | $562.19 |
| KXNASCARTOP10 | 367 | 0 | 73% | 268 | 2.8 | 1.82 | $470.28 |
| KXNFLANYTD+model | 0 | 0 |  | 0 |  |  | $500.00 |
| KXNFLRECYDS+model | 1715 | 35 | 48% | 814 | -4.88 | -1.79 | $187.69 |
| KXITFMATCH+no30 | 3145 | 20 | 72% | 2265 | -0.95 | -1.55 | $289.71 |
