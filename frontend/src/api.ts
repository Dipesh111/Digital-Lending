export type Role = 'CUSTOMER' | 'OFFICER' | 'MANAGER' | 'ADMIN';
export type Status = 'DRAFT' | 'SCORING' | 'IN_REVIEW' | 'WITH_MANAGER' | 'APPROVED' | 'REJECTED' | 'ACCEPTED' | 'WITHDRAWN' | 'OFFER_EXPIRED';
export type Kind = 'PAN' | 'SALARY' | 'BANK';

export interface User { id: string; email: string; full_name: string; role: Role }
export interface Session { token: string; expires_at: string; user: User }
export interface Config { test_mode: boolean; min_amount: number; max_amount: number; min_months: number; max_months: number; today: string }
export interface Doc { id: string; kind: Kind; filename: string; size: number }
export interface Application {
  id: string; reference: string; status: Status; date_of_birth: string; monthly_income: number; existing_emis: number;
  amount: number; months: number; emi: number; emi_share: number | null; reason: string | null; created_at: string;
  submitted_at: string | null; decided_at: string | null; offer_until: string | null; loan_id: string | null;
  documents: Doc[]; missing_documents: Kind[];
}
export interface StaffApplication extends Application {
  customer: string; email: string; phone: string | null; age: number; score: number | null;
  score_result: 'PASS' | 'MANUAL' | 'TOO_LOW' | null; above_officer_limit: boolean; your_turn: boolean;
}
export interface Check { emi: number; emi_share: number | null; eligible: boolean; checks: { rule: string; label: string; passed: boolean }[] }
export interface Loan {
  id: string; reference: string; status: 'ACTIVE' | 'CLOSED'; principal: number; months: number; emi: number; started_on: string;
  closed_on: string | null; principal_left: number; paid_count: number;
  next: { number: number; due_on: string; emi: number; late_fee: number; to_pay: number; overdue: boolean } | null;
  instalments: { number: number; due_on: string; emi: number; interest: number; principal: number; balance: number; late_fee: number; status: string; paid_on: string | null }[];
  payments: Payment[];
}
export interface Payment { id: string; kind: 'EMI' | 'CLOSURE'; instalment_number: number | null; amount: number; status: 'SUCCESS' | 'FAILED'; created_at: string }
export interface Page<T> { items: T[]; page: number; size: number; total: number }

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string, public fields: Record<string, string> = {}) {
    super(message);
  }
}

const KEY = 'digital-lending.session';

export function savedSession(): Session | null {
  try {
    const s = JSON.parse(localStorage.getItem(KEY) ?? 'null') as Session | null;
    return s && new Date(s.expires_at) > new Date() ? s : null;
  } catch {
    return null;
  }
}

export function saveSession(s: Session | null) {
  if (s) localStorage.setItem(KEY, JSON.stringify(s));
  else localStorage.removeItem(KEY);
}

interface Options { method?: string; body?: unknown; headers?: Record<string, string> }

async function send(path: string, { method = 'GET', body, headers = {} }: Options = {}): Promise<Response> {
  const token = savedSession()?.token;
  const form = body instanceof FormData;
  let res: Response;
  try {
    res = await fetch('/api/v1' + path, {
      method,
      headers: { ...(body !== undefined && !form && { 'Content-Type': 'application/json' }), ...(token && { Authorization: `Bearer ${token}` }), ...headers },
      body: body === undefined ? undefined : form ? body : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, 'OFFLINE', 'We cannot reach the server. Check your connection and try again.');
  }
  // A declined payment (402) is an ordinary answer with a body, not a failure of the call.
  if (!res.ok && res.status !== 402) {
    const p = await res.json().catch(() => ({}));
    if (res.status === 401 && token && p.code === 'UNAUTHORIZED') window.dispatchEvent(new Event('signed-out'));
    if (res.status === 413 && !p.code) p.message = 'Use a file of 5 MB or less.';
    throw new ApiError(res.status, p.code ?? 'ERROR', p.message ?? 'Something went wrong. Try again.', p.fields);
  }
  return res;
}

export const api = async <T,>(path: string, options?: Options) => (await send(path, options)).json() as Promise<T>;
export const file = async (path: string) => (await send(path)).blob();

/** Saves a file from the API. The request needs the sign-in token, so a plain link would not work. */
export async function save(path: string, name: string) {
  const url = URL.createObjectURL(await file(path));
  Object.assign(document.createElement('a'), { href: url, download: name }).click();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

/** Works on plain http too, where crypto.randomUUID does not exist. */
export const newKey = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, '0')).join('');
export const message = (e: unknown) => (e instanceof Error ? e.message : 'Something went wrong. Try again.');
export const rupees = (n: number) => '₹' + n.toLocaleString('en-IN');
const format = (iso: string, o: Intl.DateTimeFormatOptions) => new Intl.DateTimeFormat('en-IN', { timeZone: 'Asia/Kolkata', ...o }).format(new Date(iso));
export const day = (iso: string) => format(iso, { day: 'numeric', month: 'short', year: 'numeric' });
export const when = (iso: string) => format(iso, { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit', hour12: true });
export const DOCS: Record<Kind, string> = { PAN: 'PAN card', SALARY: 'Last 3 salary slips', BANK: '6-month bank statement' };
export const STATUS: Record<string, string> = {
  DRAFT: 'Draft', SCORING: 'Checking credit score', IN_REVIEW: 'With a loan officer', WITH_MANAGER: 'With a manager', APPROVED: 'Approved',
  REJECTED: 'Not approved', ACCEPTED: 'Loan started', WITHDRAWN: 'Withdrawn', OFFER_EXPIRED: 'Offer expired', ACTIVE: 'Active', CLOSED: 'Closed',
  DUE: 'Due', OVERDUE: 'Overdue', PAID: 'Paid', CANCELLED: 'Cancelled', RUNNING: 'Loading', DONE: 'Done', FAILED: 'Failed',
};
