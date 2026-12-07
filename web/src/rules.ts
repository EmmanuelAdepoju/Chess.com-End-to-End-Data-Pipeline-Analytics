// Same rules as the API, checked here first so typos don't cost a request.

const USERNAME = /^[A-Za-z0-9_-]{1,50}$/;
const EMAIL = /^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$/;

export const checkUsername = (u: string): string | null =>
  USERNAME.test(u.trim()) ? null : "That doesn't look like a Chess.com username.";

export const checkEmail = (e: string): string | null =>
  EMAIL.test(e.trim()) ? null : "That email address doesn't look right.";

/** The year the site wraps: last year through 31 January (local date), then this year. */
export const defaultYear = (now = new Date()): number =>
  now.getMonth() === 0 ? now.getFullYear() - 1 : now.getFullYear();
