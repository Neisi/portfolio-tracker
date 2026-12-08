<img width="897" height="213" alt="logo_mobile_light" src="https://github.com/user-attachments/assets/a4c47631-a716-49fc-ab3a-c75d2b8b7147" />

# Dividend Portfolio Tracker

A self-hosted portfolio and dividend tracking application focused on long-term investing, passive income, and financial independence.

Portfolio Tracker helps you keep track of your investments, understand your portfolio structure, monitor dividend income, and work towards your personal income goals.

Built with Python, Flask, JavaScript, and Chart.js.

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

## What Makes This Version Different?

Compared with the original [GavrielP1/SALARY-2045](https://github.com/GavrielP1/SALARY-2045), this version focuses on extending the portfolio management and dividend tracking experience.

| Area | Extended functionality |
|---|---|
| Holdings | Bank-specific positions, duplicate tickers across banks, optional ISIN |
| Watchlist | Separate stock/ETF watchlist with saved reference prices, live comparison, target prices, and notes |
| Banking | Multiple banks and individual tax allowances |
| Currency | EUR-based portfolio valuation with USD and GBP conversion |
| Logos | Server-side logo retrieval and local caching |
| Calendar | Personal ICS subscription with token protection and QR code |
| Performance | Interactive performance treemap with multiple time periods |
| Risk analysis | Portfolio beta and differentiated stock/ETF dividend scoring |
| Interface | Responsive layouts and dark/light themes |

The original repository remains the foundation. This project builds on it with additional functionality and ongoing independent development.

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

## Installation

### Docker

Docker is the recommended deployment method.

1. Clone this repository.
2. Configure the application using the provided Docker configuration.
3. Make sure the persistent data directory is mounted as a volume.
4. Start the application using Docker Compose.

```bash
docker compose up -d
```

The application is then available at:

```text
http://localhost:5000
```

### Run Locally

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

## Persistent Data

The application stores portfolio settings and cached data in the `data/` directory.

Depending on usage, this includes:

| File / Directory | Purpose |
|---|---|
| `data/holdings.json` | Portfolio positions |
| `data/watchlist.json` | Watchlist entries and saved reference prices |
| `data/banks.json` | Banks and tax allowances |
| `data/goal.json` | Income goal and milestones |
| `data/calendar_token.json` | Personal ICS subscription token |
| `data/logos/` | Locally cached company logos |
| `data/financials_cache/` | Cached financial data |
| `data/watchlist.json` | Investment watchlist entries |

**Important:** Mount the `data/` directory as a persistent Docker volume. Otherwise, portfolio data, watchlist entries, settings, cached logos, and the calendar subscription token may be lost when the container is recreated.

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
