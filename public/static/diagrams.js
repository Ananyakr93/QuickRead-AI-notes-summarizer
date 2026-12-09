let graphs = [];
let frame;

function drawGraph(graph) {
    const canvas = graph.querySelector("canvas");
    const width = graph.clientWidth;
    const height = graph.clientHeight;
    if (!width || !height) return;

    const context = canvas.getContext("2d");
    if (!context) return;
    const scale = window.devicePixelRatio || 1;
    canvas.width = Math.ceil(width * scale);
    canvas.height = Math.ceil(height * scale);
    context.scale(scale, scale);

    const container = graph.getBoundingClientRect();
    const nodes = new Map();
    for (const node of graph.querySelectorAll("[data-node]")) {
        const box = node.getBoundingClientRect();
        nodes.set(node.dataset.node, {
            x: box.left - container.left + box.width / 2,
            y: box.top - container.top + box.height / 2,
            halfWidth: box.width / 2,
            halfHeight: box.height / 2,
        });
    }

    const color = getComputedStyle(graph).getPropertyValue("--diagram-line").trim();
    context.strokeStyle = context.fillStyle = color;
    context.lineWidth = 1.6;
    context.lineCap = "round";
    for (const link of graph.querySelectorAll("[data-start]")) {
        const from = nodes.get(link.dataset.start);
        const to = nodes.get(link.dataset.end);
        if (from && to) drawLink(context, from, to, nodes, width);
    }
    canvas.hidden = false;
}

function drawLink(context, from, to, nodes, width) {
    const vertical = Math.abs(to.y - from.y) > Math.min(from.halfHeight, to.halfHeight);
    const direction = Math.sign(vertical ? to.y - from.y : to.x - from.x) || 1;
    if (vertical && hasObstruction(from, to, nodes)) {
        drawBypass(context, from, to, nodes, width, direction);
        return;
    }
    const start = {
        x: vertical ? from.x : from.x + direction * from.halfWidth,
        y: vertical ? from.y + direction * from.halfHeight : from.y,
    };
    const end = {
        x: vertical ? to.x : to.x - direction * to.halfWidth,
        y: vertical ? to.y - direction * to.halfHeight : to.y,
    };

    context.beginPath();
    context.moveTo(start.x, start.y);
    if (vertical) {
        const midpoint = (start.y + end.y) / 2;
        context.bezierCurveTo(start.x, midpoint, end.x, midpoint, end.x, end.y);
    } else {
        context.lineTo(end.x, end.y);
    }
    context.stroke();

    drawArrow(context, end, vertical ? direction * Math.PI / 2 : direction < 0 ? Math.PI : 0);
}

function hasObstruction(from, to, nodes) {
    for (const node of nodes.values()) {
        const progress = (node.y - from.y) / (to.y - from.y);
        if (progress <= 0 || progress >= 1) continue;
        const x = from.x + progress * (to.x - from.x);
        if (Math.abs(node.x - x) < node.halfWidth + 5) return true;
    }
    return false;
}

function drawBypass(context, from, to, nodes, width, direction) {
    const span = [...nodes.values()].filter((node) =>
        node.y >= Math.min(from.y, to.y) && node.y <= Math.max(from.y, to.y));
    const left = Math.min(...span.map((node) => node.x - node.halfWidth));
    const right = Math.max(...span.map((node) => node.x + node.halfWidth));
    const side = left >= width - right ? -1 : 1;
    const bend = side < 0 ? Math.max(3, left - 12) : Math.min(width - 3, right + 12);
    const startX = from.x + side * from.halfWidth;
    const end = { x: to.x + side * to.halfWidth, y: to.y };

    context.beginPath();
    context.moveTo(startX, from.y);
    context.quadraticCurveTo(bend, from.y, bend, from.y + direction * 12);
    context.lineTo(bend, to.y - direction * 12);
    context.quadraticCurveTo(bend, end.y, end.x, end.y);
    context.stroke();
    drawArrow(context, end, side < 0 ? 0 : Math.PI);
}

function drawArrow(context, end, angle) {
    context.beginPath();
    context.moveTo(end.x, end.y);
    for (const delta of [-Math.PI / 6, Math.PI / 6]) {
        context.lineTo(end.x - 9 * Math.cos(angle + delta), end.y - 9 * Math.sin(angle + delta));
    }
    context.closePath();
    context.fill();
}

function refresh() {
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(() => graphs.forEach(drawGraph));
}

const resize = new ResizeObserver(refresh);
const theme = new MutationObserver(refresh);
theme.observe(document.documentElement, { attributeFilter: ["data-theme"] });

export function mountDiagrams(result) {
    resize.disconnect();
    graphs = Array.from(result.querySelectorAll(".diagram-graph"));
    graphs.forEach((graph) => resize.observe(graph));
    refresh();
}
