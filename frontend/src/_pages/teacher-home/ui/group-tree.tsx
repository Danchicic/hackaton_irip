"use client";

import { useState } from "react";
import { ChevronDownIcon, ChevronRightIcon } from "lucide-react";

import { Checkbox } from "@/shared/ui/checkbox";

import type { TeacherFilters } from "../api/assignments";

type Node = {
  id: string;
  label: string;
  level: 0 | 1 | 2;
  groupIds: string[];
  children: Node[];
};

function buildTree(institutes: TeacherFilters["institutes"]): Node[] {
  return institutes.map((inst) => {
    const courses: Node[] = inst.courses.map((course) => {
      const groups: Node[] = course.groups.map((g) => ({
        id: g.id,
        label: g.name,
        level: 2,
        groupIds: [g.id],
        children: [],
      }));
      return {
        id: `${inst.id}/${course.id}`,
        label: `${course.number} курс`,
        level: 1,
        groupIds: groups.map((g) => g.id),
        children: groups,
      };
    });
    return {
      id: inst.id,
      label: inst.code || inst.name,
      level: 0,
      groupIds: courses.flatMap((c) => c.groupIds),
      children: courses,
    };
  });
}

const PADDING = ["pl-0", "pl-6", "pl-12"] as const;

type GroupTreeProps = {
  institutes: TeacherFilters["institutes"];
  selected: readonly string[];
  onChange: (groupIds: string[]) => void;
};

/**
 * Дерево «институт → курс → группа» панели фильтров (экран 1а).
 * Узел отмечен, если выбраны все его группы; при частичном выборе — «выбрано 1 из 3».
 */
export function GroupTree({ institutes, selected, onChange }: GroupTreeProps) {
  const tree = buildTree(institutes);
  const [expanded, setExpanded] = useState<Record<string, boolean>>(() => {
    const initial: Record<string, boolean> = {};
    const visit = (node: Node) => {
      if (node.children.length && node.groupIds.some((g) => selected.includes(g))) initial[node.id] = true;
      node.children.forEach(visit);
    };
    tree.forEach(visit);
    if (!Object.keys(initial).length && tree[0]) initial[tree[0].id] = true;
    return initial;
  });

  const toggle = (node: Node) => {
    const all = node.groupIds.every((g) => selected.includes(g));
    const next = all
      ? selected.filter((g) => !node.groupIds.includes(g))
      : [...new Set([...selected, ...node.groupIds])];
    onChange(next);
  };

  const rows: Node[] = [];
  const walk = (node: Node) => {
    rows.push(node);
    if (expanded[node.id]) node.children.forEach(walk);
  };
  tree.forEach(walk);

  if (!rows.length) return <p className="py-2 text-muted-foreground">Групп нет</p>;

  return (
    <ul className="m-0 list-none p-0">
      {rows.map((node) => {
        const count = node.groupIds.filter((g) => selected.includes(g)).length;
        const all = node.groupIds.length > 0 && count === node.groupIds.length;
        const open = Boolean(expanded[node.id]);
        const hasKids = node.children.length > 0;
        return (
          <li key={node.id} className={`flex min-h-11 items-center gap-1 ${PADDING[node.level]}`}>
            {hasKids ? (
              <button
                type="button"
                aria-label={`${open ? "Свернуть" : "Развернуть"}: ${node.label}`}
                aria-expanded={open}
                onClick={() => setExpanded((e) => ({ ...e, [node.id]: !open }))}
                className="flex h-11 w-8 flex-none cursor-pointer items-center justify-center rounded-md text-muted-foreground outline-none hover:bg-muted focus-visible:ring-3 focus-visible:ring-ring/40"
              >
                {open ? (
                  <ChevronDownIcon aria-hidden="true" className="size-4" strokeWidth={2.2} />
                ) : (
                  <ChevronRightIcon aria-hidden="true" className="size-4" strokeWidth={2.2} />
                )}
              </button>
            ) : (
              <span className="w-8 flex-none" />
            )}
            <label className="flex min-h-11 min-w-0 flex-1 cursor-pointer items-center gap-2.5">
              <Checkbox checked={all} onCheckedChange={() => toggle(node)} className="size-[18px] bg-card" />
              <span className="truncate">{node.label}</span>
            </label>
            {count > 0 && !all && (
              <span className="flex-none text-xs text-muted-foreground">
                выбрано {count} из {node.groupIds.length}
              </span>
            )}
          </li>
        );
      })}
    </ul>
  );
}
