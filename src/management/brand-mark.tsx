const tiles = [
  [501, 419, 140], [675, 419, 140], [850, 419, 140],
  [501, 594, 140], [675, 594, 140], [850, 594, 140], [1042, 612, 105],
  [501, 769, 140], [675, 769, 140], [1234, 804, 70],
  [501, 944, 140], [675, 944, 140], [850, 944, 140], [1042, 961, 105],
  [501, 1118, 140], [675, 1118, 140], [850, 1118, 140],
  [1427, 524, 43], [1514, 1136, 28],
];

// The cropped symbol is inline so neither Webview needs to allow image requests.
export function BrandMark() {
  return <svg className="brand-mark" viewBox="421 239 1200 1200" aria-hidden="true" focusable="false">
    <rect x="421" y="239" width="1200" height="1200" fill="#0a0908"/>
    <defs>
      <filter id="frag-brand-glow" colorInterpolationFilters="sRGB">
        <feGaussianBlur stdDeviation="21"/>
      </filter>
      <g id="frag-brand-tiles" fill="#e9d5ae">
        {tiles.map(([x, y, size]) => <rect key={`${x}-${y}`} x={x} y={y} width={size} height={size}/>)}
      </g>
    </defs>
    <use href="#frag-brand-tiles" filter="url(#frag-brand-glow)" opacity=".42"/>
    <use href="#frag-brand-tiles"/>
  </svg>;
}
