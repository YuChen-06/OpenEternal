interface Tab {
  key: string;
  label: string;
}

interface Props {
  tabs: Tab[];
  activeKey: string;
  onChange: (key: string) => void;
}

export default function TabBar({ tabs, activeKey, onChange }: Props) {
  const handleKeyDown = (e: React.KeyboardEvent, tabKey: string) => {
    const currentIndex = tabs.findIndex((t) => t.key === tabKey);
    let nextIndex = currentIndex;

    if (e.key === "ArrowRight" || e.key === "ArrowDown") {
      e.preventDefault();
      nextIndex = (currentIndex + 1) % tabs.length;
    } else if (e.key === "ArrowLeft" || e.key === "ArrowUp") {
      e.preventDefault();
      nextIndex = (currentIndex - 1 + tabs.length) % tabs.length;
    } else if (e.key === "Home") {
      e.preventDefault();
      nextIndex = 0;
    } else if (e.key === "End") {
      e.preventDefault();
      nextIndex = tabs.length - 1;
    }

    if (nextIndex !== currentIndex) {
      onChange(tabs[nextIndex].key);
    }
  };

  return (
    <div className="flex border-b border-border" role="tablist" aria-orientation="horizontal">
      {tabs.map((tab) => (
        <button
          key={tab.key}
          type="button"
          role="tab"
          id={`tab-${tab.key}`}
          aria-selected={activeKey === tab.key}
          aria-controls={`tabpanel-${tab.key}`}
          tabIndex={activeKey === tab.key ? 0 : -1}
          onClick={() => onChange(tab.key)}
          onKeyDown={(e) => handleKeyDown(e, tab.key)}
          className={`px-4 py-2 text-sm font-medium transition-colors ${
            tab.key === activeKey
              ? "border-b-2 border-primary text-foreground"
              : "text-muted-foreground hover:text-foreground"
          }`}
        >
          {tab.label}
        </button>
      ))}
    </div>
  );
}
