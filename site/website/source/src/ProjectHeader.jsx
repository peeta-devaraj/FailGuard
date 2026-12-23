const pages = [
  ['You decide', '/decide.html'],
  ['Film', '/film.html'],
  ['Experimental Lab', '/live'],
  ['Study', '/study.html'],
  ['Placement Archive', '/experiment.html'],
  ['Methods', '/research.html'],
];

// Rescue Lab is not one of the menu pages, so no item is marked current.
export function ProjectHeader() {
  return <header className="mast">
    <a className="brand" href="/"><img src="/field/mark.svg" width="21" height="21" alt="" />FailGuard</a>
    <button className="btn menu-button" type="button" popoverTarget="site-nav">Menu</button>
    <nav className="site-nav" id="site-nav" popover="auto" aria-label="Main navigation">
      {pages.map(([label, href]) => <a key={href} href={href}>{label}</a>)}
    </nav>
  </header>;
}
