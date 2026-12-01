import { useState, useEffect } from "react";
import { Link, Outlet, useLocation } from "react-router-dom";
import { api } from "../lib/api";
import { useTheme } from "../lib/theme";
import { useT } from "../lib/i18n";
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupContent,
  SidebarGroupLabel,
  SidebarHeader,
  SidebarInset,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarProvider,
  SidebarTrigger,
} from "./ui/sidebar";
import { Separator } from "./ui/separator";
import {
  Home,
  User,
  Users,
  FileSearch,
  BrainCircuit,
  MessageSquare,
  Network,
  Settings,
  ScrollText,
  Cpu,
  Sun,
  Moon,
  Circle,
  Search,
} from "lucide-react";

/** Sidebar navigation sections */
const navSections = [
  {
    labelKey: "nav.section.explore" as const,
    items: [
      { to: "/query", key: "nav.query" as const, icon: Search },
      { to: "/evidence", key: "nav.evidence" as const, icon: FileSearch },
      { to: "/claims", key: "nav.claims" as const, icon: BrainCircuit },
      { to: "/graph", key: "nav.graph" as const, icon: Network },
    ],
  },
  {
    labelKey: "nav.section.work" as const,
    items: [
      { to: "/extract", key: "nav.extract" as const, icon: Cpu },
      { to: "/chat", key: "nav.chat" as const, icon: MessageSquare },
      { to: "/persons", key: "nav.persons" as const, icon: Users },
      { to: "/person/self", key: "nav.person" as const, icon: User },
    ],
  },
  {
    labelKey: "nav.section.system" as const,
    items: [
      { to: "/logs", key: "nav.logs" as const, icon: ScrollText },
      { to: "/settings", key: "nav.settings" as const, icon: Settings },
    ],
  },
];

const MOBILE_TOUCH_MENU_CLASS = "h-11 lg:h-8";

export default function Layout() {
  const t = useT();
  return (
    <SidebarProvider defaultOpen={true}>
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:absolute focus:z-50 focus:bg-primary focus:text-primary-foreground focus:px-4 focus:py-2 focus:rounded-md focus:m-2"
      >
        {t("aria.skip_to_content")}
      </a>
      <AppSidebar />
      <SidebarInset>
        <header className="flex h-12 items-center gap-2 border-b border-border px-4 md:px-4">
          <SidebarTrigger className="-ml-1 h-10 w-10 lg:h-8 lg:w-8" label={t("aria.toggle_sidebar")} />
          <Separator orientation="vertical" className="mr-2 h-4" />
        </header>
        <div id="main-content" className="flex-1 overflow-auto p-3 sm:p-4 md:p-6 scrollbar-thin-styled">
          <Outlet />
        </div>
      </SidebarInset>
    </SidebarProvider>
  );
}

function AppSidebar() {
  const t = useT();
  const location = useLocation();
  const { theme, toggleTheme } = useTheme();
  const [backendOk, setBackendOk] = useState<boolean | null>(null);

  const sections = navSections.map((section) => ({
    ...section,
    label: t(section.labelKey),
    items: section.items.map((item) => ({
      ...item,
      label: t(item.key),
    })),
  }));

  useEffect(() => {
    let alive = true;
    api
      .health()
      .then(() => {
        if (alive) setBackendOk(true);
      })
      .catch(() => {
        if (alive) setBackendOk(false);
      });
    return () => {
      alive = false;
    };
  }, []);

  return (
    <Sidebar collapsible="icon" variant="sidebar">
      <SidebarHeader>
        <SidebarMenu>
          <SidebarMenuItem>
            <SidebarMenuButton size="lg" render={<Link to="/" />}>
                <div className="flex aspect-square size-8 items-center justify-center rounded-lg bg-primary text-primary-foreground">
                  <span className="text-xs font-bold">OE</span>
                </div>
                <div className="grid flex-1 text-left text-sm leading-tight">
                  <span className="truncate font-semibold">OpenEternal</span>
                  <span className="truncate text-xs text-muted-foreground">{t("layout.subtitle")}</span>
                </div>
            </SidebarMenuButton>
          </SidebarMenuItem>
        </SidebarMenu>
      </SidebarHeader>

      <SidebarContent>
        {/* Home link */}
        <SidebarGroup>
          <SidebarGroupContent>
            <SidebarMenu>
              <SidebarMenuItem>
                <SidebarMenuButton
                  className={MOBILE_TOUCH_MENU_CLASS}
                  isActive={location.pathname === "/"}
                  render={<Link to="/" />}
                >
                  <Home />
                  <span>{t("nav.home")}</span>
                </SidebarMenuButton>
              </SidebarMenuItem>
            </SidebarMenu>
          </SidebarGroupContent>
        </SidebarGroup>

        {/* Grouped sections */}
        {sections.map((section) => (
          <SidebarGroup key={section.labelKey}>
            <SidebarGroupLabel>{section.label}</SidebarGroupLabel>
            <SidebarGroupContent>
              <SidebarMenu>
                {section.items.map((item) => {
                  const active =
                    item.to === "/"
                      ? location.pathname === "/"
                      : location.pathname.startsWith(item.to);
                  return (
                    <SidebarMenuItem key={item.to}>
                      <SidebarMenuButton
                        className={MOBILE_TOUCH_MENU_CLASS}
                        isActive={active}
                        render={<Link to={item.to} />}
                      >
                        <item.icon />
                        <span>{item.label}</span>
                      </SidebarMenuButton>
                    </SidebarMenuItem>
                  );
                })}
              </SidebarMenu>
            </SidebarGroupContent>
          </SidebarGroup>
        ))}
      </SidebarContent>

      <SidebarFooter>
        <SidebarMenu>
          <SidebarMenuItem>
            <SidebarMenuButton className={MOBILE_TOUCH_MENU_CLASS} onClick={toggleTheme}>
              {theme === "dark" ? <Sun /> : <Moon />}
              <span>{theme === "dark" ? t("layout.theme.light") : t("layout.theme.dark")}</span>
            </SidebarMenuButton>
          </SidebarMenuItem>
          <SidebarMenuItem>
            <SidebarMenuButton className={MOBILE_TOUCH_MENU_CLASS} disabled>
              <Circle
                className={`size-2 fill-current ${
                  backendOk === null
                    ? "text-muted-foreground"
                    : backendOk
                      ? "text-green-500"
                      : "text-destructive"
                }`}
              />
              <span className="text-xs text-muted-foreground">
                {backendOk === null
                  ? t("layout.backend.checking")
                  : backendOk
                    ? t("layout.backend.connected")
                    : t("layout.backend.disconnected")}
              </span>
            </SidebarMenuButton>
          </SidebarMenuItem>
        </SidebarMenu>
      </SidebarFooter>
    </Sidebar>
  );
}
