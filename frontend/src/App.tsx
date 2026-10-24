import { Arena, Classifieds, Exchange, Footer, FrontPage, Masthead, Ticker, WantedBoard } from "./sections";
import { useEdition, useNow } from "./data";

export default function App() {
  const { guildId, hasDefault, news, bounties, world, chart, status, switchEdition } = useEdition();
  const now = useNow();
  const territories = chart?.features.map((feature) => feature.properties?.territory?.state) ?? [];
  const numbers = {
    claimed: territories.filter((state) => state === "pirate_territory").length,
    contested: territories.filter((state) => state === "contested").length,
    crews: world.crew_count,
    fights: world.live_fights.length,
    posters: bounties.filter((bounty) => bounty.id !== undefined).length,
  };

  return (
    <div className="sheet">
      <Masthead issue={news.length} guildId={guildId} hasDefault={hasDefault} onSwitch={switchEdition} />
      <Ticker headlines={news.slice(0, 6).map((article) => article.headline)} />
      <main>
        {status && guildId && !news.length && <p className="status" role="status">{status}</p>}
        <FrontPage news={news} chart={chart} numbers={numbers} status={status} />
        <Arena live={world.live_fights} recent={world.recent_fights} now={now} />
        <Exchange crews={world.crews} total={world.crew_count} />
        <WantedBoard bounties={bounties} />
        <Classifieds />
      </main>
      <Footer />
    </div>
  );
}
