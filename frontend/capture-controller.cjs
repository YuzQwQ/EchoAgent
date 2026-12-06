const SOURCE_OPTIONS = { types: ['window', 'screen'], thumbnailSize: { width: 0, height: 0 }, fetchWindowIcons: false };

class CaptureController {
    constructor(getSources, onRevoke = () => {}) {
        this.getSources = () => getSources(SOURCE_OPTIONS);
        this.onRevoke = onRevoke;
        this.selected = null;
        this.generation = 0;
    }
    metadata(source) {
        if (!source || typeof source.id !== 'string' || !/^(window|screen):[\w:.-]{1,160}$/.test(source.id)) return null;
        return { id: source.id, name: String(source.name || '未命名来源').slice(0, 160), kind: source.id.startsWith('screen:') ? 'screen' : 'window' };
    }
    async list() {
        return (await this.getSources()).map((s) => this.metadata(s)).filter(Boolean).slice(0, 200);
    }
    revoke(notify = true) {
        const hadSelection = !!this.selected;
        this.generation += 1;
        this.selected = null;
        if (hadSelection && notify) this.onRevoke();
        return true;
    }
    async select(id) {
        this.revoke();
        const generation = this.generation;
        if (typeof id !== 'string' || id.length > 170) return null;
        const source = (await this.list()).find((s) => s.id === id);
        if (generation !== this.generation || !source) return null;
        this.selected = { ...source, used: false };
        return source;
    }
    async take() {
        const selected = this.selected, generation = this.generation;
        if (!selected || selected.used) return null;
        selected.used = true;
        const sources = await this.getSources();
        if (generation !== this.generation) return null;
        const source = sources.find((s) => s.id === selected.id);
        if (!source) this.revoke();
        return source || null;
    }
}
module.exports = { CaptureController };
