# Model-free "no" seller paper tests (other markets)

One $500 paper bankroll per series; rule in kalshi/paper_markets.py. Series marked +model use the NFL model as veto (markets/nfl/paper.py).

| Series | Orders | Open | Fill rate | Fills settled | ¢/contract | t | Bankroll |
|---|---:|---:|---:|---:|---:|---:|---:|
| KXITFMATCH | 3326 | 25 | 75% | 2463 | -1.08 | -2.96 | $144.43 |
| KXNASCARRACE | 295 | 0 | 72% | 213 | -0.22 | -0.45 | $499.77 |
| KXLIGAMXSPREAD | 347 | 4 | 57% | 194 | -4.46 | -1.08 | $453.25 |
| KXLALIGASPREAD | 254 | 1 | 46% | 116 | 0.6 | 0.12 | $501.46 |
| KXNFLANYTD | 0 | 0 |  | 0 |  |  | $500.00 |
| KXNFLRECYDS | 1862 | 41 | 58% | 1048 | -5.61 | -2.56 | $111.53 |
| KXCLUBFBTTS | 0 | 0 |  | 0 |  |  | $500.00 |
| KXUCLCORNERS | 159 | 0 | 44% | 70 | 12.37 | 1.46 | $620.16 |
| KXUFCMOF | 353 | 0 | 43% | 152 | -1.21 | -0.55 | $465.39 |
| KXNBAFTM | 0 | 0 |  | 0 |  |  | $500.00 |
| KXNCAAMENTION | 0 | 0 |  | 0 |  |  | $500.00 |
| KXNCAAMB1HSPREAD | 1063 | 31 | 19% | 198 | -5.91 | -1.42 | $376.46 |
| KXNBA3D | 586 | 13 | 51% | 292 | 2.68 | 1.82 | $555.04 |
| KXNASCARTOP10 | 367 | 0 | 73% | 268 | 2.8 | 1.82 | $470.28 |
| KXNFLANYTD+model | 0 | 0 |  | 0 |  |  | $500.00 |
| KXNFLRECYDS+model | 1494 | 35 | 50% | 730 | -5.27 | -1.76 | $201.39 |
| KXITFMATCH+no30 | 2730 | 22 | 76% | 2058 | -1.25 | -1.99 | $273.36 |
