# Market sentiment "buzzword" tracker

Builds a weekly digest of the terms gaining and losing attention in a sector, how the tone around them changed, and which holdings may be exposed. The first sector is technology: NVIDIA, Microsoft, AMD, Amazon, Alphabet and Broadcom.

It gives research prompts. It is not investment advice, and no link to stock returns has been shown.

## Run it

```sh
pip install -r requirements.txt
export SEC_USER_AGENT="your name your@email"   # the SEC asks for a contact; without it, filings are skipped
export TIINGO_API_KEY="..."                    # optional, for stock prices; free personal key from tiingo.com
python -m tracker --end 2026-12-25
```

The first run downloads nine weeks of news and the FinBERT model. Finished days and scores are cached in `data/`, so later weeks are quicker. The digest is written to `digests/` as a web page and as JSON. Keep every week's JSON as a record of what was flagged at the time.

## How it works

1. **Collect.** Every English headline and summary in [GDELT's](https://www.gdeltproject.org/) public article list, keeping those that name a company or a sector term. SEC filings are listed with links, but their text is not scored.
2. **Count.** Copies of the same headline count once. Each term's share of sector stories is compared with its average over the previous eight weeks.
3. **Discover.** Two- and three-word phrases that jumped, even if they are not on the tracked list.
4. **Score.** The original sentence around each term, from -1 to +1. At most 150 stories per term per week are scored.
5. **Stage.** New (hardly seen before), accelerating (at least 1.5 times usual and higher than last week) or fading (at most half its recent high).
6. **Map.** Each tracked term has a direct, indirect or negative link to each holding, set by hand in the config. The digest adds up how much of the portfolio is tied to each active story.
7. **Compare.** Tone against each stock's return and the sector fund's (XLK), read together only when the tone change is larger than chance would usually produce. Revenue, gross margin and free cash flow come from SEC filings.
8. **Pick.** The three stories most worth investigating, by size, growth and portfolio weight, each with a next question.

## Forecast and keep score

Each run adds three questions to `forecasts.csv`, such as "Will 'Export controls' come up in at least 31.2 of every 1,000 sector stories next week?" The bar is 1.5 times the story's old average. Each comes with the past rate, which is how often stories standing about as far above or below the line cleared it a week later, over the last year.

1. Before the check date, write your chance of yes in `probability`, from 0 to 100. Add your reason in `why`.
2. The next weekly run settles the coverage questions from the news counts. A question left blank is marked `skipped` and never counts.
3. Add your own questions with `kind` set to `event`, such as a law or an earnings result. Word them so anyone could check the answer, and set `outcome` to `yes` or `no` on the date.

The digest shows your track record: how often things happened when you said about 70%, and your Brier score (the average squared miss, where lower is better) against always using the past rate. Wait for 20 to 30 forecasts before reading much into it. Three a week gets there in about two months.

`python -m tracker.practice --out practice.html` builds a practice page with 20 random past weeks, scored at once. Practice results stay out of `forecasts.csv`.

These questions are about news coverage. A good record on them does not show skill at picking stocks.

## Revenue at risk

`config/scenarios.json` holds low, middle and high cases for a story, and the digest shows them when that story is flagged. Low is sales already identified as affected, high is all revenue from the region, and middle adds `middle_share` of the difference. The 25% middle share is a placeholder. The China figures come from articles quoting the filings, so confirm them before publishing.

## Does it work?

`history/technology.json` holds weekly counts and tone for November 2025 to December 2026, which gives 52 testable weeks.

**How long flagged stories last** (`python -m tracker.backtest`). Share of stories still at 1.5 times their old share of coverage or more:

| Later | Flagged stories | Unflagged stories |
|---|---|---|
| 1 week | 51 of 107 (48%) | 13% |
| 4 weeks | 37 of 101 (37%) | 15% |
| 8 weeks | 26 of 95 (27%) | 17% |

So a flag does pick out stories that stay bigger than usual, but about half cool off within a week.

**What the stocks did next** (`python -m tracker.backtest --prices`). This needs your own `TIINGO_API_KEY`. It prints to your screen and saves nothing, because the free plan does not allow results made from its data to be stored or shared. Do not commit or publish what it prints.

Both tests flatter the tracker somewhat: the tracked terms and exposure rules were chosen in December 2026, with the year already known. Automatically found phrases are not tested.

To extend the history: `python -m tracker.history --start 2025-11-01 --end <last Friday>`.

## Change it

- `config/technology.json`: companies, tracked terms, their next questions, exposure and noise filters. Copy it for another sector and pass `--config`.
- `config/sample_portfolio.csv`: made-up weights. Keep real holdings out of a public repository and pass `--portfolio`.
- `--model`: another Hugging Face model with positive and negative labels, or `lexicon` for a small built-in word list.

## Accuracy

`python -m tracker.evaluate config/labels.csv` checks a model against 100 sentences. Claude labelled them, so review the labels before quoting the result.

| Model | Right | Negatives caught | Scored the opposite way |
|---|---|---|---|
| FinBERT | 65 of 100 | 30 of 37 | 1 |
| Word list | 65 of 100 | 14 of 37 | 1 |

FinBERT often reads neutral news as positive or negative (27 of 53 neutral sentences right). Trust a change in tone more than the score itself.

## Licences

FinBERT (`ProsusAI/finbert`) is CC BY-NC-SA 4.0, which does not allow commercial use. Check this before using it in anything that earns money. GDELT allows any use with a citation and link. Tiingo's free plan does not allow sharing, publishing or keeping its data. The tracker leaves prices out of `digests/` and writes them only to `private/latest-with-prices.html`, which git ignores and each run overwrites.

## Tests

`python -m pytest tests`
