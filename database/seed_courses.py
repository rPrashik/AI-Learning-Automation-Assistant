"""Demonstration catalogue records, intentionally independent of any provider."""

CATEGORIES = (
    "Data Science and AI", "Business and Management", "Data Analytics",
    "Software Development", "Digital Marketing", "Finance",
)
DIFFICULTIES = ("Beginner", "Intermediate", "Advanced")

# title, category index, difficulty index, hours, INR, description,
# prerequisites, skills, syllabus, and outcome.
COURSES = (
    ("Python for Data Science", 0, 0, 18, 899, "Clean and summarize public datasets in Python notebooks.",
     "Basic computer literacy", "Python, pandas, NumPy, visualization",
     "Notebook basics; Data cleaning; Exploratory analysis", "Produce a reproducible dataset report."),
    ("Applied Machine Learning", 0, 1, 30, 1499, "Train and evaluate supervised models on tabular data.",
     "Python and basic statistics", "scikit-learn, regression, classification, evaluation",
     "Baselines; Feature preparation; Validation; Model comparison", "Compare models on held-out data."),
    ("Generative AI and Prompt Engineering", 0, 1, 20, 1199, "Design, test and evaluate prompts for practical language-model tasks.",
     "Basic Python and familiarity with APIs", "LLMs, prompting, evaluation, structured output",
     "Prompt patterns; Structured extraction; Error analysis; Safety", "Build a prompt evaluation set."),
    ("Business Fundamentals", 1, 0, 12, 699, "Understand how firms create value, earn revenue and control costs.",
     "None", "business models, revenue, operations, finance",
     "Value proposition; Revenue and cost; Operations; Metrics", "Map a simple business model."),
    ("Entrepreneurship and Startup Management", 1, 0, 22, 1099, "Test a venture idea before committing substantial time or money.",
     "None", "customer discovery, MVP, experimentation, unit economics",
     "Problem interviews; MVP design; Experiments; Unit economics", "Write a testable venture plan."),
    ("Business Strategy and Management", 1, 1, 24, 1299, "Turn competitive analysis into a focused strategic plan.",
     "Business fundamentals", "SWOT, positioning, strategy, decision making",
     "Industry analysis; SWOT; Trade-offs; Execution", "Draft a strategy with measurable milestones."),
    ("SQL for Data Analytics", 2, 0, 16, 799, "Answer business questions with relational data and SQL.",
     "Basic spreadsheet skills", "SQL, joins, aggregation, window functions",
     "SELECT and filtering; Joins; Grouping; Window functions", "Query a sample sales database."),
    ("Power BI and Business Intelligence", 2, 1, 23, 1199, "Build a dashboard from a cleaned data model.",
     "Spreadsheet and basic data skills", "Power BI, DAX, Power Query, dashboards",
     "Import and transform; Data models; Measures; Dashboard design", "Publish a sample KPI dashboard."),
    ("Advanced Excel for Business Analytics", 2, 1, 21, 999, "Analyze operational data with formulas, pivots and scenarios.",
     "Basic Excel formulas", "Excel, pivot tables, Power Query, forecasting",
     "Lookups; Pivots; Data refresh; Scenario models", "Build an interactive workbook."),
    ("Python Programming", 3, 0, 20, 899, "Write and test small programs with core Python tools.",
     "None", "Python, functions, collections, pytest",
     "Variables; Control flow; Functions; Files and tests", "Ship a tested command-line program."),
    ("Full Stack Web Development", 3, 1, 42, 1799, "Build a small browser application backed by a database.",
     "Basic HTML, CSS, and JavaScript", "HTML, CSS, JavaScript, HTTP, databases",
     "Browser UI; HTTP; Database models; Integration", "Deliver a small full-stack application."),
    ("Backend Development and APIs", 3, 2, 32, 1599, "Design reliable APIs with validation and integration tests.",
     "Python functions and basic SQL", "REST, HTTP, authentication, testing",
     "API design; Validation; Auth basics; Integration tests", "Implement and document a tested API."),
    ("Digital Marketing Fundamentals", 4, 0, 14, 749, "Plan and measure a campaign across common digital channels.",
     "None", "marketing funnels, conversion, analytics, campaign planning",
     "Audience; Channel selection; Campaign briefs; Measurement", "Write a measurable campaign brief."),
    ("Search Engine Optimization", 4, 1, 18, 949, "Audit a website and plan fixes based on search intent.",
     "Basic website literacy", "SEO, search intent, content auditing, web analytics",
     "Keyword research; Technical checks; Content briefs; Reporting", "Deliver a prioritized SEO audit."),
    ("Social Media Marketing", 4, 0, 16, 849, "Create a content calendar and evaluate posts using engagement data.",
     "None", "social media, content planning, audience research, metrics",
     "Audience insights; Content calendar; Creative testing; Analytics", "Build a two-week campaign plan."),
    ("Financial Management Fundamentals", 5, 1, 24, 1199, "Read financial statements and analyze business cash needs.",
     "Basic arithmetic and spreadsheets", "cash flow, budgeting, ratios, working capital",
     "Statements; Cash forecasts; Ratios; Working capital", "Prepare a cash-flow and budget analysis."),
    ("Accounting for Beginners", 5, 0, 16, 799, "Record sample transactions and build basic statements.",
     "None", "accounting, ledgers, trial balance, financial statements",
     "Double entry; Journals; Trial balance; Statements", "Reconcile a sample set of accounts."),
    ("Investment and Risk Management", 5, 1, 22, 1249, "Compare illustrative investments and their sources of risk.",
     "Basic percentages and finance vocabulary", "diversification, market risk, liquidity, credit risk",
     "Risk and return; Diversification; Liquidity; Scenario analysis", "Explain risk trade-offs in a hypothetical portfolio."),
)


def seed_courses(conn) -> None:
    """Insert demonstration courses without overwriting existing catalogue entries."""
    conn.executemany("""
        INSERT INTO courses (
            title, category, difficulty, duration_hours, price, description,
            prerequisites, skills, syllabus, learning_outcomes
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(title) DO NOTHING
    """, (
        (title, CATEGORIES[category], DIFFICULTIES[level], *fields)
        for title, category, level, *fields in COURSES
    ))
