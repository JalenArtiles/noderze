"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { Backpack, Building2, Compass, FileText, GraduationCap, Handshake, House, Mail, Send, Settings, ShieldCheck, SquareKanban, TrendingUp, Users } from "lucide-react";

const GROUPS: [string, [string, string, any][]][] = [
  ["Discover", [["/", "Home", House], ["/companies", "Companies", Building2], ["/opportunities", "All roles", Compass], ["/programs", "ASE and SE programs", GraduationCap], ["/internships", "Applied Computing Spring Internships", Backpack], ["/sales-internships", "Spring Sales Internships", Handshake]]],
  ["Apply", [["/applications", "Applications", SquareKanban], ["/replies", "Replies", Mail], ["/outreach", "Outreach", Send], ["/resume", "Resume", FileText], ["/contacts", "Contacts", Users], ["/approvals", "Approvals", ShieldCheck]]],
  ["Grow", [["/skills", "Skills roadmap", TrendingUp], ["/settings", "Settings", Settings]]],
];

export default function Nav() {
  const path = usePathname();
  // The live bar polls for updates every minute and shares the counts it gets.
  const [counts, setCounts] = useState<Record<string, number>>({});
  useEffect(() => {
    const on = (e: Event) => setCounts((c) => ({ ...c, ...(e as CustomEvent).detail }));
    window.addEventListener("noderze:counts", on);
    return () => window.removeEventListener("noderze:counts", on);
  }, []);
  // Red counts: what Noderze found or changed on its own since you last opened the page.
  const badge: Record<string, number> = {
    "/internships": counts.internships || 0, "/sales-internships": counts["sales-internships"] || 0,
    "/applications": counts.applications || 0, "/replies": counts.replies || 0, "/outreach": counts.outreach || 0,
  };
  return (
    <nav className="nav" aria-label="Main">
      <Link href="/" className="brand"><img src="/icon-192.png" alt="" /><div><b>Noderze</b><span>Your route to Sales Engineering</span></div></Link>
      {GROUPS.map(([g, links]) => (
        <div key={g}><div className="group">{g}</div>
          {links.map(([href, l, Icon]) => (
            <Link key={href} href={href} className={`link ${(href === "/" ? path === "/" : path.startsWith(href)) ? "active" : ""}`}><Icon aria-hidden />{l}
              {badge[href] > 0 && <span className="badge" aria-label={`${badge[href]} new`}>{badge[href] > 99 ? "99+" : badge[href]}</span>}</Link>))}
        </div>))}
    </nav>
  );
}
