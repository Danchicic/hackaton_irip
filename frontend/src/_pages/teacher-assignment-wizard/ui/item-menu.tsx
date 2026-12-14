"use client";

import { ArrowDownIcon, ArrowUpIcon, EllipsisIcon, PencilIcon, Trash2Icon } from "lucide-react";

import { Button } from "@/shared/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/shared/ui/dropdown-menu";

type ItemMenuProps = {
  /** Подпись кнопки для скринридера: «Действия: требование 3». */
  label: string;
  onEdit: () => void;
  onDelete: () => void;
  onMoveUp?: () => void;
  onMoveDown?: () => void;
  disabled?: boolean;
};

/** Меню «Действия» пункта списка (как меню строки на экране 1): изменить, порядок, удалить. */
export function ItemMenu({ label, onEdit, onDelete, onMoveUp, onMoveDown, disabled }: ItemMenuProps) {
  return (
    <DropdownMenu modal={false}>
      <DropdownMenuTrigger asChild>
        <Button
          variant="ghost"
          size="icon-sm"
          aria-label={label}
          disabled={disabled}
          className="-my-1.5 flex-none text-muted-foreground hover:bg-muted hover:text-foreground"
        >
          <EllipsisIcon aria-hidden="true" className="size-5" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-[200px]">
        <DropdownMenuItem onSelect={onEdit}>
          <PencilIcon aria-hidden="true" />
          Изменить
        </DropdownMenuItem>
        {onMoveUp && (
          <DropdownMenuItem onSelect={onMoveUp}>
            <ArrowUpIcon aria-hidden="true" />
            Поднять выше
          </DropdownMenuItem>
        )}
        {onMoveDown && (
          <DropdownMenuItem onSelect={onMoveDown}>
            <ArrowDownIcon aria-hidden="true" />
            Опустить ниже
          </DropdownMenuItem>
        )}
        <DropdownMenuItem variant="destructive" onSelect={onDelete}>
          <Trash2Icon aria-hidden="true" />
          Удалить
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
