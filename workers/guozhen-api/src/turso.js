/** Turso（libSQL）HTTP /v2/pipeline 客户端，无第三方依赖。 */

/** 一次请求执行多条语句，返回与 statements 对齐的行数组。 */
export async function turso(env, statements) {
  if (!env.TURSO_URL || !env.TURSO_TOKEN) {
    throw new Error("TURSO_URL / TURSO_TOKEN 未配置");
  }
  const endpoint = `${env.TURSO_URL.replace(/\/+$/, "")}/v2/pipeline`;
  const response = await fetch(endpoint, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${env.TURSO_TOKEN}`,
    },
    body: JSON.stringify({
      requests: [
        ...statements.map(({ sql, args = [] }) => ({
          type: "execute",
          stmt: { sql, args: args.map(toArg) },
        })),
        { type: "close" },
      ],
    }),
  });
  if (!response.ok) {
    const detail = await response.text();
    throw new Error(`Turso ${response.status}: ${detail.slice(0, 200)}`);
  }
  const payload = await response.json();
  return statements.map((_, index) => {
    const result = payload.results[index];
    if (!result || result.type === "error") {
      throw new Error(result?.error?.message || "Turso 执行失败");
    }
    const cols = result.response.result.cols.map((col) => col.name);
    return result.response.result.rows.map((row) => {
      const record = {};
      row.forEach((value, i) => { record[cols[i]] = fromValue(value); });
      return record;
    });
  });
}

function toArg(value) {
  if (value === null || value === undefined) return { type: "null" };
  if (typeof value === "number") {
    return Number.isInteger(value)
      ? { type: "integer", value: String(value) }
      : { type: "float", value };
  }
  return { type: "text", value: String(value) };
}

function fromValue(value) {
  switch (value.type) {
    case "integer": return Number(value.value);
    case "float": return Number(value.value);
    case "text": return value.value;
    case "blob": return value.value || "";
    default: return null;
  }
}
