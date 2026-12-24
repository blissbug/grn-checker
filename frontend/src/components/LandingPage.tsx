interface Props {
  maxUploadMb: number;
  onOpenChecker: () => void;
}

function scrollToSection(id: string) {
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  document.getElementById(id)?.scrollIntoView({
    behavior: reduceMotion ? "auto" : "smooth",
    block: "start",
  });
}

export function LandingPage({ maxUploadMb, onOpenChecker }: Props) {
  return (
    <div className="landing">
      <section className="hero" aria-labelledby="hero-heading">
        <div className="hero__inner">
          <h1 id="hero-heading" className="hero__title">
            Billed vs. received.
            <br />
            <span>Checked in one go.</span>
          </h1>
          <p className="hero__lede">
            Drop in a sales invoice and its Goods Received Note. GRN Checker reconciles the two, so
            you see what doesn&apos;t match before you sign it off.
          </p>
          <div className="hero__actions">
            <button type="button" className="btn btn--primary btn--lg" onClick={onOpenChecker}>
              Start reconciling
            </button>
            <button
              type="button"
              className="btn btn--secondary btn--lg"
              onClick={() => scrollToSection("how")}
            >
              See how
            </button>
          </div>
        </div>
        <img
          className="hero__art"
          src="/pixel-delivery.png"
          alt="Pixel art of a delivery truck, stacked crates and two workers checking a delivery among green hills"
        />
      </section>

      <section className="stats-strip" aria-label="Supported documents">
        <span>1 invoice + 1 GRN</span>
        <span>Text-based PDFs</span>
        <span>Up to {maxUploadMb} MB each</span>
        <span>Past checks in History</span>
      </section>

      <section id="how" className="levels" aria-labelledby="how-heading">
        <h2 id="how-heading" className="landing-heading">
          Three levels to clear
        </h2>
        <div className="levels__grid">
          <article className="level-card level-card--sun">
            <div className="level-card__tag">LV 1</div>
            <h3>Upload the invoice</h3>
            <p>Drop the sales invoice PDF into the first slot, or click to browse.</p>
          </article>
          <article className="level-card level-card--coral">
            <div className="level-card__tag">LV 2</div>
            <h3>Add the GRN</h3>
            <p>Put the matching Goods Received Note in the second slot.</p>
          </article>
          <article className="level-card level-card--mint">
            <div className="level-card__tag">LV 3</div>
            <h3>Run reconciliation</h3>
            <p>
              Check the result, resolve anything flagged for review, and find it again later under
              History.
            </p>
          </article>
        </div>
      </section>

      <section className="mismatch-band" aria-labelledby="mismatch-heading">
        <div className="mismatch-band__inner">
          <div className="mismatch-band__copy">
            <h2 id="mismatch-heading">Spot the mismatch</h2>
            <p>
              Line up what was billed with what actually arrived. Colour and a written label mark
              each line, so the odd one out is easy to find.
            </p>
          </div>
          <div className="example-card">
            <div className="example-card__note">Example only, made-up items</div>
            <table className="example-table">
              <thead>
                <tr>
                  <th scope="col">Item</th>
                  <th scope="col" className="num">
                    Billed
                  </th>
                  <th scope="col" className="num">
                    Received
                  </th>
                  <th scope="col">Status</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <td>Item A</td>
                  <td className="num">40</td>
                  <td className="num">40</td>
                  <td>
                    <span className="status-label status-label--matched">Match</span>
                  </td>
                </tr>
                <tr>
                  <td>Item B</td>
                  <td className="num">25</td>
                  <td className="num">22</td>
                  <td>
                    <span className="status-label status-label--short">Short 3</span>
                  </td>
                </tr>
                <tr>
                  <td>Item C</td>
                  <td className="num">10</td>
                  <td className="num">12</td>
                  <td>
                    <span className="status-label status-label--over">Extra 2</span>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </section>

      <section id="faq" className="faq" aria-labelledby="faq-heading">
        <h2 id="faq-heading" className="landing-heading">
          Questions
        </h2>
        <details open>
          <summary>Can I upload a scanned document?</summary>
          <p>
            No. Both files need to be text-based PDFs. If you can select the words in the PDF, it is
            usually text-based.
          </p>
        </details>
        <details>
          <summary>How large can a file be?</summary>
          <p>Up to {maxUploadMb} MB for each PDF.</p>
        </details>
        <details>
          <summary>How many documents per check?</summary>
          <p>One sales invoice and one GRN.</p>
        </details>
        <details>
          <summary>Can I try it without my own files?</summary>
          <p>
            Yes. Choose <strong>Open checker</strong> above, then <strong>Try a sample</strong> next
            to Run reconciliation.
          </p>
        </details>
        <details>
          <summary>What happens to rows that need review?</summary>
          <p>
            They stay labelled <strong>Needs review</strong> with no numeric shortage until you
            approve, correct, or reject the proposed pairing in the inspector.
          </p>
        </details>
      </section>

      <section className="cta-band" aria-labelledby="cta-heading">
        <h2 id="cta-heading">Got a delivery to check?</h2>
        <button type="button" className="btn btn--dark btn--lg" onClick={onOpenChecker}>
          Start reconciling
        </button>
      </section>

      <footer className="site-footer">GRN Checker · Invoice to GRN reconciliation</footer>
    </div>
  );
}
