/* Review the exported picture AND its mix, rather than a muted source preview. */
(() => {
  const button = document.createElement('button');
  button.id = 'reviewFinalShot';
  button.textContent = '播放本镜及前后衔接（含声音）';
  button.className = 'primary';
  document.querySelector('#timeline + .toolbar').prepend(button);
  let stopAt = null;
  let intent = 0;
  const player = document.getElementById('preview');
  player.addEventListener('timeupdate', () => {
    if (stopAt !== null && player.currentTime >= stopAt) {
      player.pause(); stopAt = null;
    }
  });
  const render = renderEditor;
  renderEditor = function (...args) {
    render(...args);
    button.disabled = !base || base.status !== 'ready' || dirty || !selected;
    button.title = dirty ? '当前改动尚未导出，请先生成新版' : '使用已导出的完整声画，便于检查镜头连接';
  };
  button.onclick = safely(async () => {
    if (dirty || base.status !== 'ready') throw new Error('当前修改尚未导出，无法试听对应成片');
    const c = base.snapshot.clips.find(c => c.id === selected);
    if (!c) return;
    const ticket = ++intent;
    showPreview(base);
    if (player.readyState < 1) await new Promise((resolve, reject) => {
      player.addEventListener('loadedmetadata', resolve, {once: true});
      player.addEventListener('error', () => reject(new Error('成片读取失败')), {once: true});
    });
    if (ticket !== intent) return;
    const fps = base.snapshot.fps;
    stopAt = Math.min(player.duration, (c.start_frame + c.duration_frames) / fps + 0.6);
    player.currentTime = Math.max(0, c.start_frame / fps - 0.6);
    player.muted = false;
    await player.play();
    player.scrollIntoView({behavior: 'smooth', block: 'center'});
  });
})();
