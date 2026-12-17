const runtime = "https://cdn.jsdelivr.net/pyodide/v0.27.7/full/";
const modes = ["hoshiwatari", "morinokyo", "shiome", "shirasagijo", "kintsugi", "karakuri", "tomoshibi"];

async function initialize() {
  importScripts(runtime + "pyodide.js");
  const files = ["app.py", "rules.py", "pieces.py", "ai_settings.py", "variant_ai.py", "lantern_ai.py", "web/local_game.py"];
  for (const mode of modes) {
    files.push("variants/" + mode + ".json", "variants/" + mode + "_openings.json");
  }
  const [python, sources] = await Promise.all([
    loadPyodide({indexURL: runtime}),
    Promise.all(files.map(async file => {
      const response = await fetch("../" + file);
      if (!response.ok) throw new Error(file + " を読み込めませんでした。");
      return response.text();
    })),
  ]);
  python.FS.mkdir("variants");
  files.forEach((file, index) => python.FS.writeFile(file.replace("web/", ""), sources[index]));
  return python.runPython("from local_game import play\nplay");
}

const ready = initialize();
self.onmessage = async ({data}) => {
  try {
    const play = await ready;
    self.postMessage(JSON.parse(play(JSON.stringify(data))));
  } catch (error) {
    self.postMessage({error: error.message});
  }
};
