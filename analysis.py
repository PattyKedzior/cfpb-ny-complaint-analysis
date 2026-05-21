"""
analysis.py
-----------
Runs analytical SQL queries against the complaints SQLite database produced
by etl.py, prints findings to the console, and saves charts to /charts/.

Queries demonstrate:
  - Aggregation and GROUP BY
  - CTEs (Common Table Expressions)
  - Window functions (RANK, LAG, running totals)
  - Subqueries and filtering
"""

import sqlite3
import os
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker

DB_PATH    = "complaints.db"
CHARTS_DIR = "charts"
os.makedirs(CHARTS_DIR, exist_ok=True)

STYLE_COLOR  = "#1a3a5c"   
ACCENT_COLOR = "#c0392b"   


def run(con: sqlite3.Connection, sql: str) -> pd.DataFrame:
    return pd.read_sql_query(sql, con)


#QUERY 1: Top 10 complaint categories 

Q1 = """
SELECT
    product,
    COUNT(*)                                        AS total_complaints,
    ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2) AS pct_of_total
FROM complaints
GROUP BY product
ORDER BY total_complaints DESC
LIMIT 10;
"""

# QUERY 2: Companies with most unresolved / disputed complaints 

Q2 = """
WITH company_stats AS (
    SELECT
        company,
        COUNT(*)                            AS total,
        SUM(CASE WHEN consumer_disputed = 1 THEN 1 ELSE 0 END) AS disputed,
        ROUND(AVG(timely_response) * 100, 1)  AS pct_timely
    FROM complaints
    GROUP BY company
    HAVING total >= 100          -- only companies with meaningful volume
),
ranked AS (
    SELECT *,
           RANK() OVER (ORDER BY disputed DESC) AS dispute_rank
    FROM company_stats
)
SELECT company, total, disputed, pct_timely, dispute_rank
FROM ranked
WHERE dispute_rank <= 15
ORDER BY dispute_rank;
"""

# QUERY 3: Monthly complaint volume trend (last 36 months) 

Q3 = """
WITH monthly AS (
    SELECT
        month,
        COUNT(*) AS complaints
    FROM complaints
    WHERE month >= DATE('now', '-36 months')
    GROUP BY month
)
SELECT
    month,
    complaints,
    SUM(complaints) OVER (ORDER BY month ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS running_total,
    complaints - LAG(complaints) OVER (ORDER BY month) AS mom_change
FROM monthly
ORDER BY month;
"""

# QUERY 4: Response quality by product 

Q4 = """
SELECT
    product,
    COUNT(*)                                        AS total,
    ROUND(AVG(timely_response)  * 100, 1)           AS pct_timely,
    ROUND(AVG(consumer_disputed) * 100, 1)          AS pct_disputed,
    RANK() OVER (ORDER BY AVG(consumer_disputed) DESC) AS dispute_rank
FROM complaints
GROUP BY product
HAVING total >= 200
ORDER BY pct_disputed DESC;
"""

# QUERY 5: Top issues within highest-complaint product 

Q5 = """
WITH top_product AS (
    SELECT product
    FROM complaints
    GROUP BY product
    ORDER BY COUNT(*) DESC
    LIMIT 1
)
SELECT
    c.issue,
    COUNT(*)  AS complaints,
    ROUND(AVG(c.consumer_disputed) * 100, 1) AS pct_disputed
FROM complaints c
JOIN top_product t ON c.product = t.product
GROUP BY c.issue
ORDER BY complaints DESC
LIMIT 10;
"""


#Charts

def bar_chart(df, x_col, y_col, title, xlabel, ylabel, filename, color=STYLE_COLOR, rotate=30):
    fig, ax = plt.subplots(figsize=(10, 5))
    ax.barh(df[x_col][::-1], df[y_col][::-1], color=color)
    ax.set_title(title, fontsize=13, fontweight="bold", pad=12)
    ax.set_xlabel(ylabel)
    ax.xaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _: f"{int(x):,}"))
    ax.spines[["top", "right"]].set_visible(False)
    plt.tight_layout()
    plt.savefig(os.path.join(CHARTS_DIR, filename), dpi=150)
    plt.close()
    print(f"  Saved: charts/{filename}")


def line_chart(df, x_col, y_col, title, filename):
    fig, ax = plt.subplots(figsize=(12, 4))
    ax.plot(df[x_col], df[y_col], color=STYLE_COLOR, linewidth=2)
    ax.fill_between(df[x_col], df[y_col], alpha=0.15, color=STYLE_COLOR)
    ax.set_title(title, fontsize=13, fontweight="bold", pad=12)
    ax.set_ylabel("Complaints")
    tick_step = max(1, len(df) // 8)
    ax.set_xticks(df[x_col][::tick_step])
    ax.tick_params(axis="x", rotation=30)
    ax.spines[["top", "right"]].set_visible(False)
    plt.tight_layout()
    plt.savefig(os.path.join(CHARTS_DIR, filename), dpi=150)
    plt.close()
    print(f"  Saved: charts/{filename}")


#Main

def main():
    con = sqlite3.connect(DB_PATH)

    print("\n" + "="*60)
    print("  CFPB NY Consumer Complaint Analysis")
    print("="*60)

    # Q1
    print("\n[1] Top 10 Complaint Categories")
    q1 = run(con, Q1)
    print(q1.to_string(index=False))
    bar_chart(q1, "product", "total_complaints",
              "Top 10 Consumer Complaint Categories — New York",
              "Product", "# of Complaints", "top_products.png")

    # Q2
    print("\n[2] Companies with Most Disputed Complaints (min. 100 complaints)")
    q2 = run(con, Q2)
    print(q2.to_string(index=False))
    bar_chart(q2, "company", "disputed",
              "Companies with Most Disputed Complaints — New York",
              "Company", "# Disputed", "top_disputed_companies.png",
              color=ACCENT_COLOR)

    # Q3
    print("\n[3] Monthly Complaint Volume Trend (last 36 months)")
    q3 = run(con, Q3)
    print(q3.to_string(index=False))
    line_chart(q3, "month", "complaints",
               "Monthly Consumer Complaints — New York (36-Month Trend)",
               "monthly_trend.png")

    # Q4
    print("\n[4] Response Quality by Product")
    q4 = run(con, Q4)
    print(q4.to_string(index=False))

    # Q5
    print("\n[5] Top Issues Within Highest-Volume Product")
    q5 = run(con, Q5)
    print(q5.to_string(index=False))
    bar_chart(q5, "issue", "complaints",
              "Top Issues — Highest-Volume Product Category (NY)",
              "Issue", "# Complaints", "top_issues.png")

    con.close()
    print("\nDone. Charts saved to /charts/")


if __name__ == "__main__":
    main()
