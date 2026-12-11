"use client";

import { createComponentImplementation } from "@a2ui/react";
import { CommonSchemas as C } from "@a2ui/web_core/v1_0";
import { ButtonApi, CardApi, CheckBoxApi, ChoicePickerApi, DateTimeInputApi, SliderApi, TextFieldApi } from "@a2ui/web_core/catalogs/basic/v1";
import { useId, useRef, useState, type ReactNode } from "react";
import { z } from "zod";

export function bindingPath(fields: Record<string, unknown>, key: string) {
  const value = fields[key];
  return value && typeof value === "object" && "@path" in value && typeof value["@path"] === "string" ? value["@path"] : undefined;
}

function InputGroup({ label, errors, errorsRef, dirty, children }: {
  label?: string; errors?: string[]; errorsRef?: (element: Element | null) => void; dirty?: boolean; children: ReactNode;
}) {
  return <label className="generated-field" data-invalid={dirty && !!errors?.length}>
    {label && <span>{label}</span>}
    {children}
    {dirty && !!errors?.length && <small ref={errorsRef}>{errors.join(". ")}</small>}
  </label>;
}

const Card = createComponentImplementation({
  ...CardApi, schema: CardApi.schema.extend({ selected: C.DynamicBoolean.optional() }),
}, ({ props, buildChild }) =>
  <section className="ui-panel ui-card" data-selected={props.selected || undefined}>{buildChild(props.child)}</section>);

const Button = createComponentImplementation(ButtonApi, ({ props, buildChild }) =>
  <button type="button" className="ui-button ui-action-button" data-variant={props.variant ?? "default"} disabled={props.isValid === false}
    onClick={() => void props.action()}>{buildChild(props.child)}</button>);

const TextField = createComponentImplementation(TextFieldApi, function TextFieldView({ props, context, accessibilityRef, validationErrorsRef }) {
  const [dirty, setDirty] = useState(false);
  const control = {
    value: props.value ?? "", placeholder: props.placeholder, readOnly: !bindingPath(context.componentModel.properties, "value"),
    onBlur: () => setDirty(true),
    "aria-invalid": dirty && props.isValid === false || undefined,
  };
  return <InputGroup label={props.label} errors={props.validationErrors} errorsRef={validationErrorsRef} dirty={dirty}>
    {props.variant === "longText"
      ? <textarea {...control} ref={accessibilityRef} rows={3} onChange={event => props.setValue(event.currentTarget.value)} />
      : <input {...control} ref={accessibilityRef} type={props.variant === "obscured" ? "password" : props.variant === "number" ? "number" : "text"}
          onChange={event => props.setValue(event.currentTarget.value)} />}
  </InputGroup>;
});

const CheckBox = createComponentImplementation(CheckBoxApi, ({ props, context, accessibilityRef }) =>
  <label className="ui-check"><input ref={accessibilityRef} type="checkbox" checked={!!props.value}
    disabled={!bindingPath(context.componentModel.properties, "value")} onChange={event => props.setValue(event.currentTarget.checked)} />
    {props.label}</label>);

const ChoicePicker = createComponentImplementation(ChoicePickerApi, function ChoicePickerView({ props, context }) {
  const id = useId();
  const [query, setQuery] = useState("");
  const multi = props.variant === "multipleSelection";
  const values: string[] = props.value ?? [];
  const disabled = !bindingPath(context.componentModel.properties, "value");
  return <fieldset className="ui-options">
    {props.label && <legend>{props.label}</legend>}
    {props.filterable && <input className="ui-input" aria-label="Поиск по вариантам" placeholder="Поиск по вариантам" value={query} onChange={event => setQuery(event.currentTarget.value)} />}
    <div className={props.displayStyle === "chips" ? "ui-chips" : "ui-option-list"}>
      {props.options.filter(option => option.label.toLowerCase().includes(query.toLowerCase())).map(option => {
        const picked = values.includes(option.value);
        const choose = () => props.setValue(multi ? picked ? values.filter(value => value !== option.value) : [...values, option.value] : [option.value]);
        return props.displayStyle === "chips"
          ? <button className="ui-button" type="button" key={option.value} aria-pressed={picked} disabled={disabled} onClick={choose}>{option.label}</button>
          : <label key={option.value} className="ui-check">
              <input type={multi ? "checkbox" : "radio"} name={id} checked={picked} disabled={disabled} onChange={choose} />{option.label}
            </label>;
      })}
    </div>
  </fieldset>;
});

function dateValue(value: string | undefined, type: string) {
  if (!value) return "";
  return type === "date" ? value.slice(0, 10) : type === "datetime-local" ? value.slice(0, 19) : value;
}

const DateTimeInput = createComponentImplementation(DateTimeInputApi, function DateTimeView({ props, context, accessibilityRef, validationErrorsRef }) {
  const [dirty, setDirty] = useState(false);
  const date = props.enableDate || !props.enableTime;
  const type = date && props.enableTime ? "datetime-local" : date ? "date" : "time";
  return <InputGroup label={props.label} dirty={dirty} errors={props.validationErrors} errorsRef={validationErrorsRef}>
    <input ref={accessibilityRef} aria-label={props.label ?? (type === "time" ? "Время" : "Дата")} type={type}
      value={dateValue(props.value, type)} min={dateValue(props.min, type) || undefined} max={dateValue(props.max, type) || undefined}
      readOnly={!bindingPath(context.componentModel.properties, "value")} onBlur={() => setDirty(true)}
      onChange={event => props.setValue(event.currentTarget.value)} />
  </InputGroup>;
});

const Slider = createComponentImplementation(SliderApi, ({ props, context }) => {
  const min = props.min ?? 0;
  const max = Math.max(min, props.max);
  const value = Math.max(min, Math.min(max, props.value ?? min));
  const percent = max > min ? (value - min) / (max - min) * 100 : 0;
  return <label className="ui-slider">
    {props.label && <span>{props.label}</span>}
    <output>{value.toLocaleString("ru-RU")}</output>
    <input type="range" min={min} max={max} value={value} aria-label={props.label ?? "Значение"}
      step={props.steps && max > min ? (max - min) / props.steps : "any"}
      disabled={min === max || !bindingPath(context.componentModel.properties, "value")}
      style={{ background: `linear-gradient(to right, var(--a2ui-series-1) ${percent}%, var(--a2ui-line) ${percent}%)` }}
      onChange={event => props.setValue(event.currentTarget.valueAsNumber)} />
  </label>;
});

const SearchInput = createComponentImplementation({
  name: "SearchInput", schema: z.object({ label: C.DynamicString, value: C.DynamicString, placeholder: C.DynamicString.optional(), maxLength: z.number().optional(), submitAction: C.Action.optional() }),
}, function SearchInputView({ props, context, accessibilityRef }) {
  const id = useId();
  const input = useRef<HTMLInputElement>(null);
  const editable = !!bindingPath(context.componentModel.properties, "value");
  return <form className="generated-field" onSubmit={event => { event.preventDefault(); void props.submitAction?.(); }}>
    <label className="ui-field-label" htmlFor={id}>{props.label}</label>
    <span className="ui-search-control">
      <input id={id} ref={element => { input.current = element; accessibilityRef?.(element); }} type="search" value={props.value ?? ""} placeholder={props.placeholder} readOnly={!editable}
        maxLength={props.maxLength ?? 150} onChange={event => props.setValue(event.currentTarget.value)} />
      {editable && props.value && <button type="button" aria-label="Очистить поиск"
        onClick={() => { props.setValue(""); input.current?.focus(); }}>×</button>}
    </span>
    {props.submitAction && <button className="ui-button" type="submit">Найти</button>}
  </form>;
});

const RadioGroup = createComponentImplementation({
  name: "RadioGroup", schema: z.object({ label: C.DynamicString, value: C.DynamicString,
    options: z.union([z.array(z.object({ id: z.string(), label: C.DynamicString })), C.DynamicValue]),
    placeholder: C.DynamicString.optional(), "@checks": C.Checkable.shape["@checks"] }),
}, function RadioView({ props, context }) {
  const id = useId();
  const disabled = !bindingPath(context.componentModel.properties, "value");
  return <fieldset className="ui-options"><legend>{props.label}</legend><div className="ui-option-list">
    {Array.isArray(props.options) && props.options.map(option => <label className="ui-check" key={option.id}>
      <input type="radio" name={id} checked={option.id === props.value} disabled={disabled} onChange={() => props.setValue(option.id)} />{option.label}
    </label>)}
  </div></fieldset>;
});

const Switch = createComponentImplementation({
  name: "Switch", schema: z.object({ label: C.DynamicString, value: C.DynamicBoolean, "@checks": C.Checkable.shape["@checks"] }),
}, ({ props, context }) => <label className="ui-check">
  <input role="switch" className="ui-switch" type="checkbox" checked={!!props.value} disabled={!bindingPath(context.componentModel.properties, "value")}
    onChange={event => props.setValue(event.currentTarget.checked)} />{props.label}
</label>);

const RangeSlider = createComponentImplementation({
  name: "RangeSlider", schema: z.object({ label: C.DynamicString, value: C.DynamicValue, min: C.DynamicNumber.optional(),
    max: C.DynamicNumber, step: C.DynamicNumber.optional(), "@checks": C.Checkable.shape["@checks"] }),
}, ({ props, context }) => {
  const min = props.min ?? 0;
  const max = Math.max(min, props.max);
  const [a, b] = Array.isArray(props.value) ? props.value : [];
  const lo = typeof a === "number" ? Math.max(min, Math.min(max, a)) : min;
  const hi = typeof b === "number" ? Math.max(lo, Math.min(max, b)) : max;
  const mark = (value: number) => max > min ? (value - min) / (max - min) * 100 : 0;
  const disabled = min === max || !bindingPath(context.componentModel.properties, "value");
  return <fieldset className="ui-options ui-slider">
    <legend>{props.label}</legend><output>{lo.toLocaleString("ru-RU")} – {hi.toLocaleString("ru-RU")}</output>
    <div className="ui-range">
      <span style={{ left: `${mark(lo)}%`, width: `${mark(hi) - mark(lo)}%` }} />
      <input aria-label={`${props.label}, от`} type="range" min={min} max={max} step={props.step || "any"} value={lo} disabled={disabled}
        onChange={event => props.setValue([Math.min(hi, event.currentTarget.valueAsNumber), hi])} />
      <input aria-label={`${props.label}, до`} type="range" min={min} max={max} step={props.step || "any"} value={hi} disabled={disabled}
        onChange={event => props.setValue([lo, Math.max(lo, event.currentTarget.valueAsNumber)])} />
    </div>
  </fieldset>;
});

export const fieldComponents = [Card, Button, TextField, CheckBox, ChoicePicker, DateTimeInput, Slider, SearchInput, RadioGroup, Switch, RangeSlider];
