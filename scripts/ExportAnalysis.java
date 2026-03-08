// Ghidra headless script — export functions, strings, and cross-references
// @category Analysis

import ghidra.app.script.GhidraScript;
import ghidra.program.model.listing.*;
import ghidra.program.model.symbol.*;
import ghidra.program.model.address.*;
import ghidra.program.model.data.*;
import ghidra.program.model.mem.*;
import java.io.*;

public class ExportAnalysis extends GhidraScript {
    @Override
    public void run() throws Exception {
        String outDir = "/root/shadowrun-vr/research";

        // Export function list
        PrintWriter fw = new PrintWriter(new File(outDir, "ghidra_functions.txt"));
        FunctionIterator funcs = currentProgram.getFunctionManager().getFunctions(true);
        int funcCount = 0;
        while (funcs.hasNext()) {
            Function f = funcs.next();
            fw.printf("0x%08X  %6d bytes  %s\n",
                f.getEntryPoint().getOffset(),
                f.getBody().getNumAddresses(),
                f.getName());
            funcCount++;
        }
        fw.close();
        println("Exported " + funcCount + " functions");

        // Export defined strings
        PrintWriter sw = new PrintWriter(new File(outDir, "ghidra_strings.txt"));
        DataIterator dataIter = currentProgram.getListing().getDefinedData(true);
        int strCount = 0;
        while (dataIter.hasNext()) {
            Data data = dataIter.next();
            if (data.hasStringValue()) {
                String val = data.getDefaultValueRepresentation();
                sw.printf("0x%08X: %s\n", data.getAddress().getOffset(), val);
                strCount++;
            }
        }
        sw.close();
        println("Exported " + strCount + " strings");

        // Export memory map
        PrintWriter mw = new PrintWriter(new File(outDir, "ghidra_memory_map.txt"));
        MemoryBlock[] blocks = currentProgram.getMemory().getBlocks();
        for (MemoryBlock block : blocks) {
            mw.printf("%-20s  0x%08X - 0x%08X  %8d bytes  %s%s%s  %s\n",
                block.getName(),
                block.getStart().getOffset(),
                block.getEnd().getOffset(),
                block.getSize(),
                block.isRead() ? "R" : "-",
                block.isWrite() ? "W" : "-",
                block.isExecute() ? "X" : "-",
                block.getSourceName());
        }
        mw.close();
        println("Exported memory map (" + blocks.length + " blocks)");

        println("All exports saved to " + outDir);
    }
}
