/** 한글이나 엑셀에서 복사한 표를 탭으로 칸을 나눈 글로 바꾼다. 합쳐진 칸의 나머지 자리는 빈칸으로 둔다. 표가 없으면 null. */
export function tableText(html: string): string | null {
  const page = new DOMParser().parseFromString(html, "text/html");
  const tables = [...page.querySelectorAll("table")].filter((table) => !table.parentElement?.closest("table"));
  const rows = tables.flatMap(rowsOf);
  if (rows.length < 2) return null;
  tables.forEach((table) => table.remove());
  // 표 위의 제목 줄에 연도가 있는 경우가 많다.
  const title = textOf(page.body)
    .split("\n")
    .find((line) => /20\d\d/.test(line));
  return [...(title ? [[title]] : []), ...rows].map((cells) => cells.map(quoted).join("\t")).join("\n");
}

function rowsOf(table: HTMLTableElement): string[][] {
  const rows: string[][] = [...table.rows].map(() => []);
  [...table.rows].forEach((row, at) => {
    let column = 0;
    for (const cell of row.cells) {
      while (rows[at]![column] !== undefined) column++;
      const last = Math.min(rows.length, at + Math.max(1, cell.rowSpan));
      for (let down = at; down < last; down++) for (let over = 0; over < Math.max(1, cell.colSpan); over++) rows[down]![column + over] = "";
      rows[at]![column] = textOf(cell);
    }
  });
  return rows.map((cells) => Array.from(cells, (cell) => cell ?? ""));
}

/** 칸 안의 줄바꿈을 살린 글. */
function textOf(element: Element): string {
  element.querySelectorAll("style, script, title").forEach((each) => each.remove());
  element.querySelectorAll("br").forEach((each) => each.replaceWith("\u2028"));
  element.querySelectorAll("p, div, li").forEach((each) => each.append("\u2028"));
  return (element.textContent ?? "")
    .split("\u2028")
    .map((line) => line.replace(/\s+/g, " ").trim())
    .filter(Boolean)
    .join("\n");
}

const quoted = (cell: string) => (/[\t\n"]/.test(cell) ? `"${cell.replaceAll('"', '""')}"` : cell);
