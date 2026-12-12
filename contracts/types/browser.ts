export type BrowserStatus = 'QUEUED' | 'RUNNING' | 'PAUSED' | 'WAITING_FOR_USER' | 'SUCCEEDED' | 'FAILED' | 'CANCELLED' | 'EXPIRED';

export interface PageCapture {
  id: string;
  url: string;
  title: string;
  text: string;
  hash: string;
  observedAt: string;
  parserVersion: string;
}

export interface BrowserJob {
  id: string;
  target: string;
  status: BrowserStatus;
  epoch: number;
  sequence: number;
  deadline: string;
  code: string;
  message: string;
  captures: PageCapture[];
}

export interface BrowserControl {
  action: 'guide' | 'pause' | 'resume' | 'finish' | 'cancel';
  epoch: number;
  key: string;
  target?: string;
}
