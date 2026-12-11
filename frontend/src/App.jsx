import React, { useCallback, useEffect, useState } from "react";
import { NavLink, Route, Routes } from "react-router-dom";

async function api(path, opts) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...opts,
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.summary || data.detail || res.statusText);
  return data;
}

// 右侧索引：避开纹深左栏 / 热格顶栏步骤条句式
const NAV = [
  ["/", "时序总册"],
  ["/hline", "行距刻度"],
  ["/vline", "场距刻度"],
  ["/sync", "同步脉宽"],
  ["/porch", "消隐肩宽"],
  ["/window", "有效窗格"],
  ["/coords", "坐标校尺"],
  ["/synth", "综合净室"],
  ["/dual", "双册对读"],
  ["/neighbor", "邻签禁串"],
  ["/collision", "当拍口径"],
  ["/suite", "通关总页"],
  ["/guide", "使用须知"],
];

function Panel({ title, data, err, busy, onRefresh, extra }) {
  return (
    <section className="panel">
      <div className="panel-tools">
        {onRefresh && (
          <button type="button" disabled={busy} onClick={onRefresh}>
            {busy ? "处理中…" : "刷新"}
          </button>
        )}
        {extra}
      </div>
      {err && <p className="err">{err}</p>}
      {data?.ok === true && <span className="chip ok">本项过关</span>}
      {data?.ok === false && <span className="chip bad">本项未过</span>}
      <h2>{data?.title || title}</h2>
      <p className="summary">{data?.summary || (busy ? "读取中…" : "暂无数据")}</p>
      {!!data?.lines?.length && (
        <ol className="facts">
          {data.lines.map((line, i) => (
            <li key={i}>{line}</li>
          ))}
        </ol>
      )}
      {data?.report && <pre className="memo">{data.report}</pre>}
      {data?.table?.headers && (
        <table>
          <thead>
            <tr>
              {data.table.headers.map((h) => (
                <th key={h}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {(data.table.rows || []).map((row, i) => (
              <tr key={i}>
                {row.map((cell, j) => (
                  <td key={j}>{cell}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}

function useUi(path, method = "GET") {
  const [data, setData] = useState(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const load = useCallback(async () => {
    setBusy(true);
    setErr("");
    try {
      const d = await api(path, method === "POST" ? { method: "POST", body: "{}" } : undefined);
      setData(d);
    } catch (e) {
      setErr(String(e.message || e));
    } finally {
      setBusy(false);
    }
  }, [path, method]);
  useEffect(() => {
    if (method === "GET") load();
  }, [load, method]);
  return { data, err, busy, load };
}

function Page({ title, path, method = "GET", runLabel }) {
  const { data, err, busy, load } = useUi(path, method);
  return (
    <Panel
      title={title}
      data={data}
      err={err}
      busy={busy}
      onRefresh={method === "GET" ? load : undefined}
      extra={
        method === "POST" ? (
          <button type="button" disabled={busy} onClick={load}>
            {busy ? "执行中…" : runLabel || "执行"}
          </button>
        ) : null
      }
    />
  );
}

function Shell({ children }) {
  return (
    <div className="frame">
      <header className="mast">
        <div>
          <p className="eyebrow">扫描线时序工作台</p>
          <h1>场序</h1>
        </div>
        <p className="blurb">
          把行场同步、消隐肩、有效窗和综合净室摊在可核对的杂志栏里。不是队列水位台，也不是温度格网台。
        </p>
      </header>
      <div className="body">
        <main className="stage">{children}</main>
        <aside className="index">
          <p className="index-label">索引</p>
          <nav>
            {NAV.map(([to, label]) => (
              <NavLink key={to} to={to} end={to === "/"} className={({ isActive }) => (isActive ? "on" : "")}>
                {label}
              </NavLink>
            ))}
          </nav>
        </aside>
      </div>
      <footer className="chrono">
        <span>行拍</span>
        <i />
        <span>场拍</span>
        <i />
        <span>有效窗</span>
        <i />
        <span>综合</span>
      </footer>
    </div>
  );
}

function CollisionPage() {
  const [data, setData] = useState(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState("");

  const load = useCallback(async () => {
    setErr("");
    try {
      setData(await api("/api/collision-policy"));
    } catch (e) {
      setErr(String(e.message || e));
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const choose = async (policy) => {
    setBusy(policy);
    setErr("");
    try {
      // 先持久化翻转（冷启动沿用），再按新口径跑 RTL 对拍刷新实测证据；
      // 两步都完成后返回的视图在裁定与硬件计数上同口径同步。
      const saved = await api("/api/collision-policy", {
        method: "POST",
        body: JSON.stringify({ policy }),
      });
      if (saved?.ok === false) {
        setData(saved);
        throw new Error(saved.summary || "口径设置被拒绝");
      }
      setData(await api("/api/collision/run", { method: "POST", body: "{}" }));
    } catch (e) {
      try {
        setData(await api("/api/collision-policy"));
      } catch {
        /* 保留原页面数据 */
      }
      setErr(String(e.message || e));
    } finally {
      setBusy("");
    }
  };

  const runProbe = async () => {
    setBusy("run");
    setErr("");
    try {
      setData(await api("/api/collision/run", { method: "POST", body: "{}" }));
    } catch (e) {
      setErr(String(e.message || e));
    } finally {
      setBusy("");
    }
  };

  const current = (() => {
    const m = /policy=(kill|keep)/.exec((data?.lines || []).join("\n"));
    return m ? m[1] : "";
  })();

  return (
    <Panel
      title="当拍重合口径"
      data={data}
      err={err}
      busy={busy !== ""}
      onRefresh={load}
      extra={
        <span className="seg">
          <button
            type="button"
            className={current === "kill" ? "seg-btn active" : "seg-btn"}
            disabled={busy !== ""}
            onClick={() => choose("kill")}
          >
            当拍掐灭 · 基数 127
          </button>
          <button
            type="button"
            className={current === "keep" ? "seg-btn active" : "seg-btn"}
            disabled={busy !== ""}
            onClick={() => choose("keep")}
          >
            当拍仍有效 · 基数 128
          </button>
          <button type="button" disabled={busy !== ""} onClick={runProbe}>
            {busy === "run" ? "对拍中…" : "跑当拍对拍"}
          </button>
        </span>
      }
    />
  );
}

export default function App() {
  return (
    <Shell>
      <Routes>
        <Route path="/" element={<Page title="时序总册" path="/api/catalog" />} />
        <Route path="/hline" element={<Page title="行距刻度" path="/api/hline" method="POST" runLabel="跑行距" />} />
        <Route path="/vline" element={<Page title="场距刻度" path="/api/vline" />} />
        <Route path="/sync" element={<Page title="同步脉宽" path="/api/sync" />} />
        <Route path="/porch" element={<Page title="消隐肩宽" path="/api/porch" method="POST" runLabel="跑肩宽" />} />
        <Route path="/window" element={<Page title="有效窗格" path="/api/window" />} />
        <Route path="/coords" element={<Page title="坐标校尺" path="/api/coords" />} />
        <Route path="/synth" element={<Page title="综合净室" path="/api/synth" method="POST" runLabel="跑综合" />} />
        <Route path="/dual" element={<Page title="双册对读" path="/api/dual" />} />
        <Route path="/neighbor" element={<Page title="邻签禁串" path="/api/neighbor" method="POST" runLabel="跑邻签" />} />
        <Route path="/collision" element={<CollisionPage />} />
        <Route path="/suite" element={<Page title="通关总页" path="/api/suite" method="POST" runLabel="跑通关" />} />
        <Route path="/guide" element={<Page title="使用须知" path="/api/guide" />} />
      </Routes>
    </Shell>
  );
}
