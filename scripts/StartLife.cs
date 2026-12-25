using System;
using System.Diagnostics;
using System.IO;

internal static class StartLife
{
    private static int Main()
    {
        string root = AppDomain.CurrentDomain.BaseDirectory;
        string python = Path.Combine(root, @".venv\Scripts\python.exe");
        Console.Title = "Artificial Life";

        if (File.Exists(python))
        {
            Console.CancelKeyPress += (sender, key) => key.Cancel = true;
            var start = new ProcessStartInfo(python, @"scripts\run_codex_native_trial.py --panel")
            {
                WorkingDirectory = root,
                UseShellExecute = false
            };
            using (var runner = Process.Start(start))
            {
                runner.WaitForExit();
                if (runner.ExitCode == 0)
                    return 0;
            }
        }
        else
        {
            Console.Error.WriteLine("Python environment missing. See docs/model-routing.md.");
        }

        Console.WriteLine("Press Enter to close.");
        Console.ReadLine();
        return 1;
    }
}
