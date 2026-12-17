# Backtest results

Snapshot: 24h before resolution, using only price data from before that point (no look-ahead).

- Markets backtested: **99**
- Engine Brier score (lower is better): **0.1283**
- Raw market-price Brier score: **0.0573**
- The engine **did not beat** the raw market price as a forecaster.

- Markets where the engine said to bet (positive EV): **98** / 99
- Simulated return on those bets: **-35.8%** per $1 staked (total simulated profit: -35.11)

Limitation: this only covers the offline HistoricalDriftEstimator. ExternalOddsEstimator (sportsbook devig) isn't backtested — The Odds API's historical odds endpoint isn't free, so there's no way to pull past sportsbook lines without a paid plan.

## Per-market detail

| Market | Snapshot price | Engine estimate | Outcome | Suggested bet | EV/$ | Profit |
|---|---|---|---|---|---|---|
| Will Gabriel Bortoleto win the 2025 F1 United States Grand P | 0.02 | 0.02 | NO | YES | +0.02 | -1.00 |
| Will the price of Bitcoin be above $72,000 on February 13? | 0.04 | 0.26 | NO | YES | +5.40 | -1.00 |
| Will Elon Musk post 90-114 tweets from February 14 to Februa | 0.00 | 0.14 | NO | YES | +134.58 | -1.00 |
| Exact Score: Kilmarnock FC 0 - 0 Dundee FC? | 0.04 | 0.17 | NO | YES | +2.86 | -1.00 |
| Chennaiyin FC leading at halftime? | 0.01 | 0.46 | NO | YES | +90.60 | -1.00 |
| Exact Score: Al Ittihad Saudi Club 1 - 1 Al Qadisiyah Saudi  | 0.10 | 0.23 | NO | YES | +1.26 | -1.00 |
| Exact Score: US Cremonese 0 - 1 Como 1907? | 0.10 | 0.10 | NO | NO | +0.00 | +0.12 |
| Martin Baturina: 1+ shots | 0.50 | 0.50 | YES | YES | +0.00 | +0.00 |
| Liaoning Tieren FC vs. Qingdao Xihaian FC: Neither team to s | 0.07 | 0.35 | NO | YES | +4.00 | -1.00 |
| Exact Score: FK Rubin Kazan 1 - 1 FK Krasnodar? | 0.12 | 0.17 | NO | YES | +0.43 | -1.00 |
| Exact Score: Stade Briochin 2 - 3 Stade Brest 29? | 0.46 | 0.46 | NO | NO | +0.01 | +0.85 |
| Exact Score: FK Jablonec 3 - 1 FK Rīgas Futbola Skola? | 0.06 | 0.31 | NO | YES | +4.58 | -1.00 |
| Exact Score: FC St. Pauli 1910 0 - 1 SpVgg Greuther Fürth? | 0.06 | 0.29 | NO | YES | +4.20 | -1.00 |
| Exact Score: Shandong Taishan FC 3 - 0 Tianjin Jinmen Hu FC? | 0.06 | 0.34 | NO | YES | +4.98 | -1.00 |
| Delfin SC vs. Orense SC: Neither team to score first? | 0.13 | 0.46 | NO | YES | +2.53 | -1.00 |
| FC Twente to score first vs. PEC Zwolle? | 0.73 | 0.54 | NO | NO | +0.72 | +2.70 |
| Game 1: Any Player Ultra Kill? | 0.38 | 0.38 | NO | YES | +0.00 | -1.00 |
| Exact Score: Kataller Toyama 3 - 2 FC Imabari? | 0.03 | 0.37 | NO | YES | +12.38 | -1.00 |
| Montedio Yamagata vs. Yokohama FC: Both Teams to Score in Fi | 0.17 | 0.45 | NO | YES | +1.66 | -1.00 |
| Exact Score: Any Other Score? | 0.24 | 0.43 | NO | YES | +0.76 | -1.00 |
| Júbilo Iwata vs. Tokushima Vortis: Neither team to score fir | 0.10 | 0.48 | NO | YES | +4.00 | -1.00 |
| Exact Score: Any Other Score? | 0.23 | 0.45 | NO | YES | +0.94 | -1.00 |
| Exact Score: Albirex Niigata 3 - 0 Fujieda MYFC? | 0.03 | 0.42 | NO | YES | +12.27 | -1.00 |
| Exact Score: Jeju SK FC 1 - 1 Gimcheon Sangmu FC? | 0.14 | 0.29 | NO | YES | +1.07 | -1.00 |
| Exact Score: Cheonan City FC 1 - 0 Suwon Bluewings? | 0.04 | 0.35 | NO | YES | +6.88 | -1.00 |
| Exact Score: Jeju SK FC 2 - 0 Gimcheon Sangmu FC? | 0.06 | 0.36 | NO | YES | +4.97 | -1.00 |
| Exact Score: Suwon FC 1 - 2 Gimhae FC? | 0.05 | 0.30 | NO | YES | +5.51 | -1.00 |
| Exact Score: Ningbo Professional FC 2 - 3 Yanbian Longding? | 0.02 | 0.48 | YES | YES | +20.93 | +44.45 |
| Exact Score: Sutton United FC 3 - 0 Hartlepool United FC? | 0.03 | 0.42 | NO | YES | +13.76 | -1.00 |
| Exact Score: Sutton United FC 3 - 1 Hartlepool United FC? | 0.04 | 0.41 | NO | YES | +8.21 | -1.00 |
| Exact Score: Boston United FC 3 - 0 Altrincham FC? | 0.42 | 0.44 | NO | YES | +0.03 | -1.00 |
| Worthing FC to win the second half? | 0.48 | 0.48 | NO | NO | +0.00 | +0.92 |
| Exact Score: Forest Green Rovers FC 3 - 3 Boreham Wood FC? | 0.02 | 0.37 | NO | YES | +16.73 | -1.00 |
| Exact Score: Lincoln City FC 2 - 3 Portsmouth FC? | 0.02 | 0.26 | NO | YES | +10.16 | -1.00 |
| Exact Score: Preston North End FC 2 - 0 Everton FC? | 0.02 | 0.45 | NO | YES | +18.49 | -1.00 |
| Will Netflix, Inc. (NFLX) hit (LOW) $80 Week of August 31 20 | 0.68 | 0.58 | YES | NO | +0.30 | -1.00 |
| Exact Score: Al-Shamal 2 - 0 Al Shahaniya? | 0.07 | 0.38 | NO | YES | +4.43 | -1.00 |
| Exact Score: Los Angeles Galaxy 0 - 3 New England Revolution | 0.03 | 0.15 | NO | YES | +4.75 | -1.00 |
| Yokohama FC vs. Albirex Niigata: Draw at halftime? | 0.42 | 0.47 | NO | YES | +0.11 | -1.00 |
| EC Vitória vs. Grêmio FBPA: Both Teams to Score in First Hal | 0.17 | 0.41 | NO | YES | +1.41 | -1.00 |
| Will Coinbase Global, Inc. (COIN) hit (HIGH) $192.50 Week of | 0.19 | 0.39 | YES | YES | +1.05 | +4.26 |
| Will the highest temperature in Milan be 29°C on September 2 | 0.00 | 0.17 | NO | YES | +172.33 | -1.00 |
| Will the highest temperature in Atlanta be between 74-75°F o | 0.00 | 0.13 | NO | YES | +125.50 | -1.00 |
| Will Lula win the most votes in the next Brazil presidential | 0.01 | 0.02 | NO | YES | +1.48 | -1.00 |
| Exact Score: FC Dordrecht 2 - 4 FC Emmen? | 0.03 | 0.43 | NO | YES | +16.28 | -1.00 |
| Will the lowest temperature in London be 8°C on October 9? | 0.02 | 0.30 | NO | YES | +16.79 | -1.00 |
| Exact Score: FC Südtirol 4 - 3 Ascoli Calcio 1898 FC? | 0.25 | 0.39 | NO | YES | +0.59 | -1.00 |
| Exact Score: FC Südtirol 3 - 4 Ascoli Calcio 1898 FC? | 0.21 | 0.42 | NO | YES | +1.02 | -1.00 |
| Exact Score: FC Südtirol 3 - 5 Ascoli Calcio 1898 FC? | 0.20 | 0.41 | NO | YES | +1.02 | -1.00 |
| Exact Score: FC Südtirol 0 - 5 Ascoli Calcio 1898 FC? | 0.20 | 0.42 | NO | YES | +1.09 | -1.00 |
| Exact Score: Benevento Calcio 4 - 3 Cesena FC? | 0.25 | 0.37 | NO | YES | +0.50 | -1.00 |
| Exact Score: Benevento Calcio 5 - 3 Cesena FC? | 0.23 | 0.39 | NO | YES | +0.64 | -1.00 |
| Exact Score: Benevento Calcio 4 - 5 Cesena FC? | 0.36 | 0.41 | NO | YES | +0.15 | -1.00 |
| Exact Score: L.R. Vicenza 5 - 3 Pisa SC? | 0.24 | 0.43 | NO | YES | +0.74 | -1.00 |
| Exact Score: L.R. Vicenza 5 - 0 Pisa SC? | 0.23 | 0.42 | NO | YES | +0.80 | -1.00 |
| Exact Score: Dundee United FC 4 - 5 Hibernian FC? | 0.33 | 0.42 | NO | YES | +0.31 | -1.00 |
| Exact Score: Dundee United FC 3 - 4 Hibernian FC? | 0.25 | 0.40 | NO | YES | +0.65 | -1.00 |
| Exact Score: Dundee United FC 0 - 5 Hibernian FC? | 0.33 | 0.42 | NO | YES | +0.29 | -1.00 |
| Exact Score: Dundee United FC 1 - 5 Hibernian FC? | 0.35 | 0.43 | NO | YES | +0.21 | -1.00 |
| Exact Score: Falkirk FC 5 - 4 Dundee FC? | 0.12 | 0.39 | NO | YES | +2.27 | -1.00 |
| Exact Score: Falkirk FC 5 - 3 Dundee FC? | 0.12 | 0.40 | NO | YES | +2.32 | -1.00 |
| Exact Score: Falkirk FC 3 - 5 Dundee FC? | 0.12 | 0.42 | NO | YES | +2.54 | -1.00 |
| Exact Score: Falkirk FC 1 - 5 Dundee FC? | 0.09 | 0.43 | NO | YES | +3.79 | -1.00 |
| Exact Score: Heart of Midlothian FC 4 - 3 St Mirren FC? | 0.18 | 0.36 | NO | YES | +1.00 | -1.00 |
| Exact Score: Heart of Midlothian FC 0 - 4 St Mirren FC? | 0.08 | 0.40 | NO | YES | +4.09 | -1.00 |
| Exact Score: Heart of Midlothian FC 4 - 5 St Mirren FC? | 0.17 | 0.43 | NO | YES | +1.56 | -1.00 |
| Exact Score: Heart of Midlothian FC 1 - 5 St Mirren FC? | 0.15 | 0.43 | NO | YES | +1.87 | -1.00 |
| Exact Score: Heart of Midlothian FC 5 - 4 St Mirren FC? | 0.17 | 0.40 | NO | YES | +1.33 | -1.00 |
| Exact Score: Hammarby IF 1 - 0 Djurgardens IF? | 0.07 | 0.14 | NO | YES | +0.84 | -1.00 |
| Exact Score: FC Emmen 2 - 4 Almere City FC? | 0.01 | 0.37 | NO | YES | +23.40 | -1.00 |
| Exact Score: RB Leipzig 2 - 4 SV 07 Elversberg? | 0.01 | 0.06 | NO | YES | +8.83 | -1.00 |
| Albirex Niigata leading at halftime? | 0.19 | 0.44 | NO | YES | +1.30 | -1.00 |
| Forli FC leading at halftime? | 0.35 | 0.39 | NO | YES | +0.12 | -1.00 |
| Exact Score: Albacete Balompié 0 - 3 CD Eldense? | 0.02 | 0.24 | NO | YES | +12.97 | -1.00 |
| Exact Score: KAA Gent 0 - 3 RSC Anderlecht? | 0.02 | 0.30 | NO | YES | +16.51 | -1.00 |
| Exact Score: FC Koper 0 - 3 NK Maribor? | 0.02 | 0.39 | NO | YES | +16.63 | -1.00 |
| Exact Score: Sheffield Wednesday FC 0 - 3 Cambridge United F | 0.02 | 0.41 | NO | YES | +24.80 | -1.00 |
| Will Palantir (PLTR) close above $202 end of October? | 0.43 | 0.38 | NO | NO | +0.09 | +0.77 |
| Fagiano Okayama leading at halftime? | 0.20 | 0.39 | NO | YES | +0.90 | -1.00 |
| Racing Club de Lens vs. Como 1907: Both Teams to Score in Fi | 0.24 | 0.30 | NO | YES | +0.23 | -1.00 |
| Will Taylor Fritz win the 2026 Paris, France? | 0.06 | 0.17 | NO | YES | +1.77 | -1.00 |
| Exact Score: Atlas FC 4 - 3 CF Pachuca? | 0.15 | 0.25 | NO | YES | +0.71 | -1.00 |
| Exact Score: CD Universidad de Concepción 1 - 1 O'Higgins FC | 0.14 | 0.22 | NO | YES | +0.55 | -1.00 |
| Exact Score: Real Cundinamarca 0 - 2 Real Cartagena FC? | 0.07 | 0.33 | NO | YES | +3.69 | -1.00 |
| Exact Score: FC Zurich 0 - 1 Austria Lustenau? | 0.16 | 0.34 | NO | YES | +1.16 | -1.00 |
| Will NVIDIA (NVDA) finish week of November 16 above $175? | 0.03 | 0.23 | NO | YES | +5.82 | -1.00 |
| Will the highest temperature in Sao Paulo be 29°C on Novembe | 0.02 | 0.18 | NO | YES | +6.77 | -1.00 |
| Exact Score: AC Monza 4 - 1 ACF Fiorentina? | 0.01 | 0.18 | NO | YES | +13.59 | -1.00 |
| Exact Score: El Ahly SC 3 - 1 Pyramids FC? | 0.03 | 0.25 | NO | YES | +6.53 | -1.00 |
| Asyut Petroleum SC leading at halftime? | 0.10 | 0.44 | NO | YES | +3.20 | -1.00 |
| Tōkyō Verdy leading at halftime? | 0.14 | 0.34 | NO | YES | +1.41 | -1.00 |
| AS Nancy-Lorraine leading at halftime? | 0.19 | 0.22 | NO | YES | +0.14 | -1.00 |
| Exact Score: Panathinaikos Athens 2 - 2 Aris Thessaloniki? | 0.02 | 0.12 | NO | YES | +4.04 | -1.00 |
| Exact Score: Asyut Petroleum SC 3 - 2 ZED FC? | 0.12 | 0.25 | NO | YES | +0.98 | -1.00 |
| Exact Score: Liverpool FC 4 - 4 Leeds United FC? | 0.00 | 0.06 | NO | YES | +30.79 | -1.00 |
| Exact Score: UD Las Palmas 0 - 4 Celta Fortuna? | 0.00 | 0.10 | NO | YES | +23.10 | -1.00 |
| Will Charles Oliveira win in Round 1? | 0.45 | 0.43 | NO | NO | +0.02 | +0.80 |
| Exact Score: Zamora CF 2 - 0 Real Betis Balompié? | 0.09 | 0.27 | NO | YES | +2.03 | -1.00 |
| Exact Score: Al Fateh Saudi Club 3 - 1 Al Kholood Saudi Club | 0.04 | 0.20 | NO | YES | +4.52 | -1.00 |
