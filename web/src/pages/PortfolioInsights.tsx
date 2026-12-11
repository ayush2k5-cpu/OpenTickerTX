import { useId } from "react";
import { percent } from "../numbers";
import type { PortfolioData } from "../portfolio";
import "./portfolio-insights.css";

export default function PortfolioInsights({ insights }: { insights: PortfolioData["insights"] }) {
  const titleId = useId();
  const { sector_split, concentration_notices, weighted_score, score_coverage_pct } = insights;

  return (
    <section className="portfolio-section" aria-labelledby={titleId}>
      <h2 id={titleId}>Insights</h2>
      {sector_split.length === 0 ? (
        <p className="muted">Insights appear when holdings have a value.</p>
      ) : (
        <div className="portfolio-insights-grid">
          <div className="portfolio-insights-card">
            <h3>Sector split</h3>
            <ul className="portfolio-insights-split">
              {sector_split.map(({ sector, share_pct }) => (
                <li key={sector}>
                  <span>{sector}</span>
                  <strong>{percent(share_pct)}</strong>
                  <div className="portfolio-insights-track" aria-hidden="true">
                    <div style={{ width: `${share_pct}%` }} />
                  </div>
                </li>
              ))}
            </ul>
          </div>
          <div className="portfolio-insights-summary">
            <div className="portfolio-insights-card">
              <h3>Value-weighted Score</h3>
              {weighted_score == null ? (
                <p className="muted">No stock Score available.</p>
              ) : (
                <p><strong className="portfolio-insights-score">{weighted_score.toFixed(1)}</strong> / 10</p>
              )}
              {score_coverage_pct != null && (
                <p className="muted">Covers {percent(score_coverage_pct)} of your stock value.</p>
              )}
            </div>
            {concentration_notices.length > 0 && (
              <div className="portfolio-insights-card">
                <h3>Concentration</h3>
                <ul className="portfolio-insights-notices">
                  {concentration_notices.map((notice, index) => <li key={index}>{notice}</li>)}
                </ul>
              </div>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
