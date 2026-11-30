// 在原網站（https://tw-revenue-eps-tracker.chirpybench4.chatgpt.site/）登入後，
// 打開瀏覽器開發者工具的 Console，貼上執行，會下載 companies.json。
// 把它放到這個 repo 的 data/companies.json 即可。
(async () => {
  const list = await fetch('/api/companies').then(r => r.json());
  const out = {};
  for (const [code, name] of list) {
    const d = await fetch('/api/company?code=' + code).then(r => r.json());
    out[code] = { name: d.name ?? name, monthly: d.monthly, actual: d.actual,
                  snapshots: d.snapshots, history: d.history };
  }
  const blob = new Blob([JSON.stringify(out, null, 1)], { type: 'application/json' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = 'companies.json';
  a.click();
  console.log('匯出完成：', Object.keys(out).length, '家公司');
})();
