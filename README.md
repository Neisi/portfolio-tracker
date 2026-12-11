<img width="897" alt="Portfolio Tracker Logo" src="https://github.com/user-attachments/assets/a2b413fd-71ce-46cb-9ed8-8898fd56cf68" />



# Dividend Portfolio Tracker

A self-hosted portfolio and dividend tracking application focused on long-term investing, passive income, and financial independence.

Portfolio Tracker helps you keep track of your investments, understand your portfolio structure, monitor dividend income, and work towards your personal income goals.

Built with Python, Flask, JavaScript, and Chart.js.

## Screenshots

### Portfolio Overview
![Portfolio overview showing total value, performance and dividend income](https://github.com/user-attachments/assets/e327580a-2e6c-4a3e-b772-4c074b4f991c)

### Holdings
![Holdings overview with stocks, ETFs, market values and performance](https://github.com/user-attachments/assets/27bd6bc9-2993-4aba-a9a6-6816bee1f4b9)

### Dividend Income
![Dividend income dashboard with monthly and annual projections](https://github.com/user-attachments/assets/49a0af7e-dec4-47c5-ba76-3ece780030f2)

### Diversification & Risk Analysis
![Portfolio diversification showing sector allocation, portfolio concentration and risk analysis](https://github.com/user-attachments/assets/f710f00f-b5ea-48f4-9ec9-999d9ed1a181)

### Dividend Calendar
![Dividend calendar showing upcoming estimated dividend payments over the next 12 months](https://github.com/user-attachments/assets/1fde0487-c673-4965-b263-74dc08b45a90)


## Project Origin

This project is based on the original [SALARY-2045 repository by GavrielP1](https://github.com/GavrielP1/SALARY-2045).

The original project provided the foundation for this portfolio tracker. Since then, it has been independently extended and adapted with additional features, usability improvements, and integrations.

**This repository is maintained independently and is not registered as a GitHub fork.** The original project remains credited as the starting point.

See [Original SALARY-2045](https://github.com/GavrielP1/SALARY-2045) for the upstream project.

## Features

### Portfolio Overview
- Total portfolio value and invested capital
- Overall profit and loss
- Annual dividend income
- Portfolio yield and yield on cost
- Portfolio beta compared to the S&P 500
- Portfolio allocation by market value or dividend income
- Progress towards your personal income goal
- Upcoming estimated dividend payments

### Holdings Management
- Add, edit, and remove stocks and ETFs
- Track shares and average purchase prices
- Assign holdings to individual banks or brokers
- Support for the same ticker across multiple banks
- Optional ISIN support
- Current market value, gain/loss, and annual dividend income
- Search, filter, and sort portfolio positions

### Investment Watchlist
- Keep potential stocks and ETFs separate from actual portfolio holdings
- Capture the current market price when an instrument is added as a reference price
- Automatically retrieve and compare the latest market price with the saved reference price
- Show absolute and percentage price performance since addition
- Set an optional target price with an upward or downward threshold
- Indicate when the configured target price has been reached
- Add personal notes to each watchlist entry
- Edit or remove entries independently of portfolio positions

Watchlist entries do not affect portfolio valuation, allocation, dividend forecasts, income statistics, or risk analysis.

### Diversification & Risk Analysis
- Sector allocation and portfolio concentration
- Market value and income concentration by holding
- Portfolio beta analysis
- Dividend safety scoring for individual stocks
- Separate distribution profile scoring for ETFs
- Detailed explanations of the scoring methodology

The dividend safety score is a heuristic estimate based on available financial indicators. It is not an official rating and should not be interpreted as a guarantee of future dividend payments.

### Dividend Income
- Monthly and annual dividend income overview
- Historical income and forward projections
- Estimated payment dates based on dividend history
- Automatic dividend frequency detection
- Support for monthly, quarterly, semi-annual, and annual distributions
- Income breakdown by individual holding and bank

### Bank & Tax Allowance Management
- Manage multiple banks and brokers
- Assign individual holdings to their respective banks
- Configure tax allowances (Freistellungsaufträge) per bank
- Overview of total configured tax allowances
- Compare annual dividend income against each bank's allowance
- Display remaining tax allowance

### Dividend Calendar & ICS Subscription
- 12-month forward dividend calendar
- Subscribe to projected dividend payments using an ICS calendar feed
- Compatible with Google Calendar, Apple Calendar, and Outlook
- Personal subscription URL protected by a unique token
- QR code for quickly adding the calendar on mobile devices
- Copyable calendar subscription link
- Existing subscription links remain stable across application restarts when persistent data is retained

Calendar entries are based on the application's dividend forecast. They represent estimated payment dates, not confirmed payment announcements.

### Goals & Income Planning
- Define a personal annual dividend income target
- Configure individual milestones
- Track progress towards your target
- Simulate future income development
- Adjust monthly contributions, dividend growth, price growth, and investment horizon

### Performance Analysis
- Portfolio gain/loss overview
- Individual holding performance
- Price performance treemap
- Selectable periods: 1 day, 1 month, year-to-date, and 1 year
- Treemap sizing based on each holding's share of portfolio value
- Separate view of price performance and personal investment performance

### Portfolio vs. Market Benchmark Comparison
- Add custom ETFs and market indices using Yahoo Finance ticker symbols
- Automatically resolve ticker symbols to readable instrument names
- Activate, deactivate, and remove comparison markets independently
- Compare the portfolio with multiple benchmarks in a shared historical chart
- Normalize all performance series to a starting value of 100 for direct comparison
- Select comparison periods: 1 month, 3 months, 6 months, YTD, 1 year, 5 years, and maximum available history
- Use dividend-adjusted historical market prices where available
- Convert historical values into the configured portfolio display currency using historical exchange rates
- Cache historical market data to reduce repeated requests

**Portfolio history limitation:** The portfolio comparison currently simulates historical performance using today's holdings and quantities. It assumes that the current positions were held throughout the selected period. It does not reconstruct historical purchases, sales, or changes in position sizes. Therefore, the portfolio curve is an illustrative backtest, not the actual historical performance of the account.

### Dividend Predictor
- Forward dividend projections
- Historical dividend growth analysis
- Adjustable growth assumptions
- Estimated future dividend income

### Stock Deep Dive
- Detailed stock and ETF analysis
- Annual and quarterly financial data
- Revenue, net income, EPS, expenses, and free cash flow
- Dividend history and growth
- Payout ratio and margin analysis
- Forward estimates and analyst expectations
- Separate views for stocks and ETFs

### User Interface
- Responsive desktop and mobile layouts
- Dark and light themes
- Interactive charts powered by Chart.js
- Progressive Web App support
- Mobile-friendly navigation and portfolio views

### Language & Localization
- German and English interface translations
- Automatic language detection based on the browser's preferred languages
- Manual language selection in Settings
- Language selection is independent of the portfolio display currency
- Date and number formatting follows the active interface language
- Dividend calendar subscriptions (ICS) use the selected language
- Missing translation entries fall back to German
- Additional languages can be added through translation JSON files without changing the language-discovery code

## What Makes This Version Different?

Compared with the original [GavrielP1/SALARY-2045](https://github.com/GavrielP1/SALARY-2045), this version focuses on extending the portfolio management and dividend tracking experience.

| Area | Extended functionality |
|---|---|
| Holdings | Bank-specific positions, duplicate tickers across banks, optional ISIN |
| Watchlist | Separate stock/ETF watchlist with saved reference prices, live comparison, target prices, and notes |
| Banking | Multiple banks and individual tax allowances |
| Currency | Native-currency holdings with EUR, USD, GBP, and CHF portfolio display conversion |
| Logos | Server-side logo retrieval and local caching |
| Calendar | Personal ICS subscription with token protection and QR code |
| Performance | Interactive performance treemap, plus configurable historical comparison against ETFs and market indices |
| Benchmark comparison | Custom Yahoo Finance tickers, normalized performance chart, selectable periods, dividend-adjusted prices, and portfolio-currency conversion |
| Risk analysis | Portfolio beta and differentiated stock/ETF dividend scoring |
| Interface | Responsive layouts, dark/light themes, German and English localization |

The original repository remains the foundation. This project builds on it with additional functionality and ongoing independent development.

### Language & Localization

- The interface currently includes **German (`de`)** and **English (`en`)** translations.
- In **Settings**, choose **Auto** to use the first supported language in the browser's preferred language list, or select a language manually.
- If none of the browser's preferred languages is available, the application falls back to German.
- Language and portfolio currency are separate settings. Changing the interface language does not convert or change the portfolio currency.
- Dates and numbers are formatted according to the active interface language. Currency values continue to use the selected portfolio currency.
- The dividend calendar's ICS feed uses the active language as well.
- When a translation file is incomplete, missing entries are filled from the German translation. German is the default and fallback language.

#### Adding another language (developer guide)

Language files are discovered automatically from valid JSON files in `static/translations/`. The filename (without `.json`) is the language code, for example `fr.json` for French. No separate language registry or metadata file is required.

1. Copy `static/translations/en.json` or `static/translations/de.json` to `static/translations/<language-code>.json` (use a lowercase language code such as `fr`).
2. Translate the existing values while preserving the JSON structure and every key. Keep interpolation placeholders such as `{count}` or `{value}` unchanged.
3. Save the file as valid UTF-8 JSON. The backend discovers valid translation JSON files and exposes the available language codes to the frontend.
4. Restart or refresh the application and verify that the new language appears in **Settings**. The language name shown in the selector is generated by the browser's `Intl.DisplayNames` support.
5. Test the main navigation, overview, holdings, dialogs, notifications, charts, date/number formatting, and the dividend calendar/ICS feed.

For developers adding or changing interface text:

- Use `data-i18n="namespace.key"` for static HTML text.
- Use `data-i18n-placeholder`, `data-i18n-title`, and `data-i18n-aria-label` for translated attributes where applicable.
- Use `t("namespace.key")` for text created dynamically by JavaScript.
- Add or update the same key in both `de.json` and `en.json`. Other language files should use the same key structure; missing values fall back to German.
- Do not use translated text as a DOM selector or as application data. Keep stable IDs and data attributes for application logic.

**Important:** Adding a translation file makes the language available in the selector, but it does not translate the file automatically. The JSON values still need to be translated and tested. Keep German (`de.json`) complete because it is the fallback for all other languages.

### Currency & Exchange Rates

- Select the portfolio display currency in **Settings**, or use automatic selection based on the browser's regional settings.
- Supported portfolio currencies: **EUR, USD, GBP, and CHF**.
- Security prices and dividend data are retrieved in the currency supplied by the market-data provider and converted into the selected portfolio currency for portfolio views, income summaries, and the dividend calendar.
- Changing the display currency does not rewrite the original holding data.
- The selected currency is stored in `data/settings.json`.

The automatic selection currently maps US browser regions to USD, UK regions to GBP, Swiss and Liechtenstein regions to CHF, and other regions to EUR. Users can override this selection manually.

**Exchange-rate availability:** Exchange rates are retrieved from Yahoo Finance through `yfinance` and cached for 15 minutes. If a required rate cannot be retrieved, the application cannot calculate that conversion. It keeps previously cached rates when available; without a usable rate, the conversion is unavailable and a diagnostic is written to the application log. Check the container logs and the relevant Yahoo Finance currency pair if conversions are missing. Do not treat an unconverted amount as if it were already in the selected portfolio currency.

#### Adding another currency (developer guide)

Currency support is currently explicit rather than automatically discovered. To add a currency, update all of the following places:

1. Add its ISO 4217 code to `SUPPORTED_CURRENCIES` in `app.py`.
2. Add the corresponding Yahoo Finance FX pair to the rate-loading logic in `get_fx_rates()`. The current implementation derives rates as units of each currency per 1 EUR using USD-quoted pairs (for example, `EURUSD=X`, `GBPUSD=X`, and `CHFUSD=X`).
3. Add an option to the currency selector in `index.html`.
4. Add the browser-region mapping in `detectBrowserCurrency()` if automatic selection should support that currency.
5. Add its display symbol or formatting rule in `fmtHoldingCurrency()` in `index.html`.

Use the ISO currency code consistently. Verify both conversion directions, same-currency display, missing-rate handling, and a full currency switch in the portfolio, income views, and calendar before releasing the change.

**Important:** Adding a currency only to the selector is not sufficient. The backend must have a valid exchange-rate path, and the frontend must know how to display and (if desired) auto-select it.

## Data Sources & External Services

The application uses external services to retrieve market information and company logos.

| Provider | Usage |
|---|---|
| [Yahoo Finance / yfinance](https://github.com/ranaroussi/yfinance) | Market prices, dividend history, company information, and financial data |
| [Elbstream Logo API](https://api.elbstream.com/) | Company and ETF logos |
| [Chart.js](https://www.chartjs.org/) | Interactive charts and visualizations |

**Company logos:** Logos are retrieved from the Elbstream Logo API using the ticker symbol. If necessary, the application also retries the lookup using the holding's ISIN. Retrieved images are cached locally to reduce repeated external requests. A fallback image is displayed when no logo is available.

Market data and financial information depend on the availability and accuracy of external providers. Data may be delayed, incomplete, or unavailable for certain securities.

## Technology Stack

- **Backend:** Python, Flask
- **Frontend:** HTML, CSS, JavaScript
- **Charts:** Chart.js
- **Market data:** yfinance
- **HTTP requests:** Requests
- **Configuration:** python-dotenv
- **Deployment:** Docker
- **QR codes:** QRCode.js (CDNJS)

## Installation

### Docker (Recommended)

The easiest way to run portfolio-tracker is using Docker Compose and the prebuilt image from GitHub Container Registry (GHCR).

No repository clone or local image build is required.

#### 1. Create a `docker-compose.yml`

Create a directory for your installation and add the following `docker-compose.yml` file:

```yaml
services:
  portfolio-tracker:
    image: ghcr.io/neisi/portfolio-tracker:latest
    container_name: portfolio-tracker
    ports:
      - "5000:5000"
    volumes:
      - ./data:/app/data
    environment:
      - AV_API_KEY=${AV_API_KEY:-}
    restart: unless-stopped
```

#### 2. Optional: Configure Alpha Vantage

The application can optionally use an Alpha Vantage API key for additional financial data.

If you want to use this feature, create a `.env` file in the same directory as your `docker-compose.yml`:

```env
AV_API_KEY=your_api_key_here
```

You can obtain an API key from [Alpha Vantage](https://www.alphavantage.co/support/#api-key).

**Note:** The `.env` file is optional. The application can run without an Alpha Vantage API key.

#### 3. Start the application

Create the persistent data directory and start the container:

```bash
mkdir -p data
docker compose up -d
```

Docker automatically downloads the latest image from GHCR if it is not already available locally.

#### 4. Open portfolio-tracker

Once the container is running, open:

```text
http://localhost:5000
```

### Updating

To update portfolio-tracker to the latest published version, run:

```bash
docker compose pull
docker compose up -d
```

Your portfolio data and settings are preserved in the mounted `./data` directory.

### Useful Docker Commands

View container logs:

```bash
docker compose logs -f
```

Restart the application:

```bash
docker compose restart
```

Stop the application:

```bash
docker compose down
```

### Docker Image

The prebuilt Docker image is published via GitHub Container Registry:

[GitHub Container Registry – portfolio-tracker](https://github.com/neisi/portfolio-tracker/pkgs/container/portfolio-tracker)

---

## Run Locally

Requirements: Python 3.10 or newer.

Install the dependencies:

```bash
pip install flask flask-cors yfinance requests python-dotenv
```

Start the application:

```bash
python app.py
```

Open:

```text
http://localhost:5000
```

---

## Persistent Data

The application stores portfolio settings and cached data in the `data/` directory.

Depending on usage, this includes:

| File / Directory | Purpose |
|---|---|
| `data/holdings.json` | Portfolio positions |
| `data/watchlist.json` | Saved watchlist securities and reference prices |
| `data/benchmarks.json` | Configured portfolio comparison markets (Yahoo Finance tickers, names, and active status) |
| `data/banks.json` | Banks and tax allowances |
| `data/goal.json` | Income goals and milestones |
| `data/settings.json` | User settings |
| `data/calendar_token.json` | Personal ICS subscription token |
| `data/logos/` | Locally cached company logos |
| `data/financials_cache/` | Cached financial data |

**Important:** Always mount the `data/` directory as a persistent Docker volume. Otherwise, portfolio data, watchlist entries, benchmark configuration, settings, cached logos, and the calendar subscription token may be lost when the container is removed.

Never commit personal portfolio data, API credentials, or private subscription tokens to Git.

## Disclaimer

This application is intended for personal portfolio tracking and informational purposes only.

It does not provide financial, tax, or investment advice. Calculations, dividend forecasts, risk scores, and financial data may contain inaccuracies or estimates. Always verify important information independently before making investment decisions.

## Acknowledgements

Special thanks to [GavrielP1](https://github.com/GavrielP1) for creating the original [SALARY-2045 project](https://github.com/GavrielP1/SALARY-2045), which served as the foundation for this version.

Thanks also to the developers and providers of the open-source libraries and external data services used by this application.

## License

This project is based on [SALARY-2045 by GavrielP1](https://github.com/GavrielP1/SALARY-2045), which is licensed under the MIT License.

This repository continues and extends the original project independently. The original MIT license and copyright notice are retained.

See the LICENSE file for the full license text.
