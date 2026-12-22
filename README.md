QueryPilot
==========

Ask questions about a spreadsheet or database in plain English. QueryPilot shows you the answer, the query it ran and any assumptions it made along the way.

**“Which region brought in the most revenue in 2024?”**

In the [sample banking data](sample_data/monthly_revenue.csv), the West region led with **442,842,856** in revenue. To check that answer, open **Trust Trace** and look for two things. Did the query use only 2024 data? Did it add up revenue for each region before ranking them?

You can type your question or use the microphone in supported browsers. You can also view a chart when one fits the data, ask a follow-up question or download the results as a CSV.

Choose a mode
-------------

| Mode | When to use it | Example |
| --- | --- | --- |
| **Quick** | You want a short answer | What was our total revenue in 2024? |
| **Deep** | You want to review assumptions and see how the answer was checked | Which region earned the most revenue in 2024? |
| **Compare** | You want to see how figures differ across groups or periods | How much did revenue change from 2023 to 2024? |

Try it locally
--------------

You'll need Python 3.11 or later, Node.js 18 or later and a [Groq API key](https://console.groq.com).

```bash
git clone https://github.com/ishn4567/QueryPilot.git
cd QueryPilot
git switch fix/verification-and-scoring
cp .env.example .env
```

Set `GROQ_API_KEYS` in `.env` to your key. Keep this file private. Start the backend from the project folder.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cd backend
uvicorn main:app --reload
```

On Windows, activate the environment with `.venv\Scripts\activate`. In a second terminal, start the web app from the project folder.

```bash
cd frontend
npm install
npm run dev
```

Open [QueryPilot](http://localhost:3000), choose the **Monthly Revenue Data** sample or upload [monthly_revenue.csv](sample_data/monthly_revenue.csv), then try one of the questions above. The [API documentation](http://localhost:8000/docs) runs alongside the backend.

Check the answers
-----------------

The sample contains 1,800 records from 2020 through 2024. A query that accidentally leaves out the year returns **7,998,222,560** in total revenue. It runs successfully, yet it gives the wrong answer for 2024.

Use these figures to check the app. They come directly from the CSV and serve as reference answers.

| Question | Expected answer |
| --- | ---: |
| What was total revenue in 2024? | 1,836,752,131 |
| What was net profit in 2024? | 737,533,730 |
| Which region had the highest revenue in 2024, and how much was it? | West, 442,842,856 |
| How much revenue did Retail Banking earn in December 2024 across all regions? | 37,707,204 |
| How much did total revenue increase from 2023 to 2024, in absolute terms? | 120,656,602 |

To compare Quick and Deep, ask each question in a fresh chat with the same file. Record whether the answer matches, whether the app marked it as verified and how long it took. Pay particular attention to wrong answers marked as verified.

How QueryPilot checks a result
------------------------------

QueryPilot identifies the relevant columns, writes a database query in SQL and runs it. It checks for errors, missing values and empty results. A separate AI review checks whether the result answers the question.

If the query fails, QueryPilot can rewrite it. Deep and Compare can also retry when the review finds a mismatch. There are at most two retries in total. If the reviewer times out or gives an incomplete verdict, the answer stays unverified.

Deep and Compare show a score out of 100. It helps you decide what to double-check. **A score of 95 does not mean there is a 95% chance the answer is correct.** Even a correct total can lose five points because it returns just one row.

<details>
<summary>Score calculation and screenshots</summary>

The score starts at 100. Each risky assumption costs 15 points and each unknown assumption costs 10. A retry costs 10 points once, and fewer than five rows costs 5. The score cannot fall below zero. Failed queries and unverified answers receive zero.

<img src="docs/images/Screenshot%202026-04-12%20at%2015.14.14.png" alt="Confidence score and Trust Trace panel" width="85%"/>

<img src="docs/images/Screenshot%202026-04-12%20at%2015.28.29.png" alt="Trust Trace showing a self-correction retry" width="80%"/>

</details>

<details>
<summary>Architecture and developer notes</summary>

The [LangGraph workflow](backend/agents/graph.py) connects question interpretation, assumption review, SQL generation, execution, correction and verification. The final steps explain the result, recommend a chart and suggest follow-up questions.

<img src="docs/images/imag1.png" alt="QueryPilot system architecture" width="90%"/>

<img src="docs/images/Modes.png" alt="Pipeline depth per mode" width="90%"/>

<img src="docs/images/image3.png" alt="Self-correction loop" width="80%"/>

| Component | Role |
| --- | --- |
| Next.js and Recharts | Chat interface and charts |
| FastAPI | Data connections, chat, history and exports |
| DuckDB | Queries on CSV and Excel files |
| SQLAlchemy | Connections to PostgreSQL, MySQL and SQLite |
| Groq | Hosts the models that write SQL, review results and explain answers |

Set `GROQ_MODEL_SMART` and `GROQ_MODEL_FAST` to override the default models. `GROQ_API_KEYS` accepts comma-separated keys. The frontend uses `NEXT_PUBLIC_API_URL`, which defaults to `http://localhost:8000`.

Run the offline tests from the repository root with `python -m unittest discover -s tests -p test_verification_policy.py`. They simulate the model and database to test verification, retries and scoring. Use the sample questions above to check actual answers.

For Docker, run `docker compose up --build` from the project folder after configuring `.env`. See the [deployment guide](DEPLOYMENT_GUIDE.md) for hosting notes.

</details>

Before using your own data
--------------------------

Start with the sample file. QueryPilot sends questions, information about your tables and sample results to Groq. Use data you have permission to share and connect databases with read-only credentials.

The app is set up for local use. Restarting the backend clears in-memory sessions and connections. Individual source queries return up to 500 rows. Review authentication and restrict browser access to your frontend before deploying publicly.

[Apache 2.0 licence](LICENSE)
