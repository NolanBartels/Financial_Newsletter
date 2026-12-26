# Market sentiment "buzzword" tracker

Builds a weekly digest of the terms gaining and losing attention in a sector, how the tone around them changed, and which holdings may be exposed. The first sector is technology: NVIDIA, Microsoft, AMD, Amazon, Alphabet and Broadcom.

It gives research prompts. It is not investment advice, and nothing here has been tested against past returns.

## Run it

```sh
pip install -r requirements.txt
export SEC_USER_AGENT="your name your@email"   # the SEC asks for a contact; without it, filings are skipped
python -m tracker --end 2026-12-25
```

The first run downloads nine weeks of news and the FinBERT model. Finished days and scores are cached in `data/`, so later weeks are quicker. The digest is written to `digests/` as a web page and as JSON.

## How it works

1. **Collect.** Every English headline and summary in [GDELT's](https://www.gdeltproject.org/) public article list, keeping those that name a company or a sector term. SEC filings are listed with links, but their text is not scored.
2. **Count.** Copies of the same headline count once. Each term's share of sector stories is compared with its average over the previous eight weeks.
3. **Discover.** Two- and three-word phrases that jumped, even if they are not on the tracked list.
4. **Score.** The original sentence around each term, from -1 to +1. At most 150 stories per term per week are scored.
5. **Map.** Each tracked term has a direct, indirect or negative link to each holding, set by hand in the config.

## Change it

- `config/technology.json`: companies, tracked terms, exposure and noise filters. Copy it for another sector and pass `--config`.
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

FinBERT (`ProsusAI/finbert`) is CC BY-NC-SA 4.0, which does not allow commercial use. Check this before using it in anything that earns money. GDELT allows any use with a citation and link.

## Tests

`python -m pytest tests`
