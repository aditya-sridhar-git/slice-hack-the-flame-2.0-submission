import { Link } from "react-router";
import { BarChart } from "../components/BarChart";
import { Card, EmptyState, ErrorState, Loading, StatusTag, type Color } from "../components/ui";
import { config } from "../config";
import { api } from "../lib/api";
import { useAuth, useLoad, useTitle } from "../lib/hooks";

const STAT_COLORS: Color[] = ["yellow", "orange", "blue", "green"];

export function Dashboard() {
  useTitle("Dashboard");
  const { session } = useAuth();
  const { data, error, retry } = useLoad(api.dashboard);
  return (
    <>
      <h1>Hi, {session?.user.name}</h1>
      {error && <ErrorState message={error} onRetry={retry} />}
      {!data && !error && <Loading rows={4} />}
      {data && (
        <>
          <dl className="stats">
            {data.stats.map((s, i) => (
              <div key={s.label} className={`stat fill-${STAT_COLORS[i % STAT_COLORS.length]}`}>
                <dt>{s.label}</dt>
                <dd>{s.value}</dd>
              </div>
            ))}
          </dl>
          {data.recent.length === 0 ? (
            <EmptyState title={`No ${config.item.many} yet`} text="Add one and it will show up here.">
              <Link to="/app/items?new=1" className="button button-black">Add {config.item.one}</Link>
            </EmptyState>
          ) : (
            <div className="dash">
              <Card>
                <BarChart title="Cooked this week" unit={config.item.many} data={data.week.map((d) => ({ label: d.day, value: d.count }))} />
              </Card>
              <Card>
                <h2>Recently updated</h2>
                <ul className="list">
                  {data.recent.map((item) => (
                    <li key={item.id}>
                      <Link to={`/app/items/${item.id}`} className="text-link">{item.name}</Link>
                      <StatusTag status={item.status} />
                    </li>
                  ))}
                </ul>
              </Card>
            </div>
          )}
        </>
      )}
    </>
  );
}
