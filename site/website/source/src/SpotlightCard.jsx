import React from 'react';

// Adapted from React Bits Spotlight Card by David Haz. See public/licenses/react-bits/LICENSE.md.
// Only the pointer highlight is needed here; CSS hides it for reduced motion and touch.
export function SpotlightCard({children, className, ...props}) {
  function moveSpotlight(event) {
    if (event.pointerType !== 'mouse') return;
    const card = event.currentTarget;
    const bounds = card.getBoundingClientRect();
    card.style.setProperty('--spot-x', `${event.clientX - bounds.left}px`);
    card.style.setProperty('--spot-y', `${event.clientY - bounds.top}px`);
  }

  return (
    <section className={`spotlight-card ${className}`} onPointerMove={moveSpotlight} {...props}>
      {children}
    </section>
  );
}
