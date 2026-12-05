<script lang="ts">
	import {
		Chart, BarController, BarElement, LineController, LineElement, PointElement,
		CategoryScale, LinearScale, Tooltip, Filler, type ChartConfiguration
	} from 'chart.js';

	Chart.register(BarController, BarElement, LineController, LineElement, PointElement, CategoryScale, LinearScale, Tooltip, Filler);

	interface Props {
		type: 'bar' | 'line';
		labels: string[];
		values: number[];
		/** Per-bar colours (bar only). Falls back to the primary colour. */
		colors?: string[];
		horizontal?: boolean;
		datasetLabel?: string;
		/** Extra tooltip line per data index. */
		extra?: (i: number) => string;
		ariaLabel: string;
		height?: number;
	}
	let { type, labels, values, colors, horizontal = false, datasetLabel = 'Postings', extra, ariaLabel, height = 260 }: Props = $props();

	let canvas: HTMLCanvasElement;
	let themeTick = $state(0);

	$effect(() => {
		const mq = matchMedia('(prefers-color-scheme: dark)');
		const bump = () => themeTick++;
		mq.addEventListener('change', bump);
		return () => mq.removeEventListener('change', bump);
	});

	$effect(() => {
		void themeTick;
		const css = (n: string) => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
		const primary = css('--color-primary'), border = css('--color-border'), muted = css('--color-muted-foreground');
		const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
		const resolved = colors?.map((c) => (c.startsWith('var(') ? css(c.slice(4, -1)) : c));

		const config: ChartConfiguration = {
			type,
			data: {
				labels,
				datasets: [
					type === 'bar'
						? { label: datasetLabel, data: values, backgroundColor: resolved ?? primary, borderRadius: 4, maxBarThickness: 28 }
						: { label: datasetLabel, data: values, borderColor: primary, backgroundColor: primary + '22', fill: true, tension: 0.3, pointRadius: 3, pointBackgroundColor: primary }
				]
			},
			options: {
				indexAxis: horizontal ? 'y' : 'x',
				responsive: true,
				maintainAspectRatio: false,
				animation: reduce ? false : { duration: 300 },
				font: { family: css('--font-sans') },
				plugins: {
					legend: { display: false },
					tooltip: { callbacks: { afterLabel: (c) => (extra ? extra(c.dataIndex) : '') } }
				},
				scales: {
					x: { grid: { color: horizontal ? border : 'transparent' }, ticks: { color: muted }, beginAtZero: true },
					y: { grid: { color: horizontal ? 'transparent' : border }, ticks: { color: muted }, beginAtZero: true }
				}
			}
		};
		const chart = new Chart(canvas, config);
		return () => chart.destroy();
	});
</script>

<div style="position: relative; height: {height}px">
	<canvas bind:this={canvas} aria-label={ariaLabel}>{ariaLabel}</canvas>
</div>
