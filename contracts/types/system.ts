export interface Health {
  status: 'OK' | 'ERROR';
  database: 'CONNECTED' | 'UNAVAILABLE';
}

export interface UploadReceipt {
  uploadId: string;
  filename: string;
  duration: number;
  tags: Partial<Record<'title' | 'artist' | 'genre', string>>;
}
