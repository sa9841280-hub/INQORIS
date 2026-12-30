param([int]$Hwnd,[string]$Out)
Add-Type -AssemblyName System.Drawing
Add-Type -AssemblyName System.Windows.Forms
Add-Type @"
using System;
using System.Runtime.InteropServices;
public class PW {
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hWnd, out RECT lpRect);
  [DllImport("user32.dll")] public static extern IntPtr GetWindowDC(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern int ReleaseDC(IntPtr hWnd, IntPtr hDC);
  [DllImport("gdi32.dll")] public static extern IntPtr CreateCompatibleDC(IntPtr hdc);
  [DllImport("gdi32.dll")] public static extern IntPtr CreateCompatibleBitmap(IntPtr hdc, int nWidth, int nHeight);
  [DllImport("gdi32.dll")] public static extern IntPtr SelectObject(IntPtr hdc, IntPtr hgdiobj);
  [DllImport("gdi32.dll")] public static extern bool DeleteObject(IntPtr hObject);
  [DllImport("gdi32.dll")] public static extern bool DeleteDC(IntPtr hdc);
  [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr hwnd, IntPtr hdcBlt, uint nFlags);
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int Left,Top,Right,Bottom; }
}
"@
if ($Hwnd -eq 0) {
  $p = Get-Process INQORIS | Where-Object { $_.MainWindowHandle -ne 0 } | Select-Object -First 1
  $Hwnd = $p.MainWindowHandle.ToInt32()
}
$rect = New-Object PW+RECT
[PW]::GetWindowRect([IntPtr]$Hwnd, [ref]$rect) | Out-Null
$w = $rect.Right - $rect.Left
$h = $rect.Bottom - $rect.Top
$hdcWindow = [PW]::GetWindowDC([IntPtr]$Hwnd)
$hdcMem = [PW]::CreateCompatibleDC($hdcWindow)
$hBitmap = [PW]::CreateCompatibleBitmap($hdcWindow, $w, $h)
$old = [PW]::SelectObject($hdcMem, $hBitmap)
[PW]::PrintWindow([IntPtr]$Hwnd, $hdcMem, 2) | Out-Null
[PW]::SelectObject($hdcMem, $old) | Out-Null
$bmp = [System.Drawing.Image]::FromHbitmap($hBitmap)
$bmp.Save($Out, [System.Drawing.Imaging.ImageFormat]::Png)
$bmp.Dispose()
[PW]::DeleteObject($hBitmap) | Out-Null
[PW]::DeleteDC($hdcMem) | Out-Null
[PW]::ReleaseDC([IntPtr]$Hwnd, $hdcWindow) | Out-Null
Write-Host "saved $Out ${w}x${h}"
