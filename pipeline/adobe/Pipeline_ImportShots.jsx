// Pipeline_ImportShots.jsx  -  After Effects
// Creates one comp per shot from shots.json
// (made in Nuke: Pipeline > Import shots from Premiere XML).
// Run: File > Scripts > Run Script File...  (or copy into the AE Scripts folder)
// Same frame ranges as Nuke: shot starts at 1001 with handles, CUT IN / CUT OUT markers.

(function () {
    function pad(num, len) {
        var v = String(num);
        while (v.length < len) { v = "0" + v; }
        return v;
    }

    var f = File.openDialog("Select shots.json (project/03_work/shots.json)", "JSON:*.json");
    if (!f) { return; }
    f.encoding = "UTF-8";
    f.open("r");
    var txt = f.read();
    f.close();

    var man;
    try {
        man = eval("(" + txt + ")");
    } catch (e) {
        alert("Cannot read " + f.fsName + "\n" + e);
        return;
    }

    var proj = app.project;
    app.beginUndoGroup("Import shots from Premiere");
    var shotsFolder = proj.items.addFolder(man.project + "_SHOTS");
    var srcFolder = proj.items.addFolder(man.project + "_SOURCES");
    var cache = {};
    var report = [];

    for (var i = 0; i < man.shots.length; i++) {
        var s = man.shots[i];
        var item = cache[s.source];
        if (!item) {
            var file = new File(s.source_file);
            if (!file.exists) {
                report.push(s.shot + ": file not found  " + s.source_file);
                continue;
            }
            var io = new ImportOptions(file);
            if (s.is_sequence) {
                io.sequence = true;
                io.forceAlphabetical = false;
            }
            item = proj.importFile(io);
            if (s.is_sequence) {
                item.mainSource.conformFrameRate = s.fps;
            }
            item.parentFolder = srcFolder;
            cache[s.source] = item;
        }

        var frames = s.last - s.first + 1;
        var comp = proj.items.addComp(man.project + "_" + s.shot, s.width, s.height, 1.0,
                                      frames / s.fps, s.fps);
        comp.parentFolder = shotsFolder;
        try { comp.displayStartFrame = s.first; } catch (e1) { }
        comp.comment = s.clip + "  cut " + s.cut_in + "-" + s.cut_out;

        var layer = comp.layers.add(item);
        // comp time 0 = source frame src_first
        layer.startTime = -(s.src_first - s.file_first) / s.fps;
        layer.name = "PLATE";

        try {
            comp.markerProperty.setValueAtTime((s.cut_in - s.first) / s.fps, new MarkerValue("CUT IN " + s.cut_in));
            comp.markerProperty.setValueAtTime((s.cut_out - s.first) / s.fps, new MarkerValue("CUT OUT " + s.cut_out));
        } catch (e2) { }
        report.push(s.shot + ": " + s.clip + "  " + s.first + "-" + s.last);
    }
    app.endUndoGroup();

    var msg = "Imported " + man.shots.length + " shots from " + man.sequence + "\n\n" + report.join("\n");
    if (!proj.file) {
        var aeDir = new Folder(man.project_root + "/03_work/ae");
        var target = new File(aeDir.fsName + "/" + man.project + "_shots_v001.aep");
        if (confirm(msg + "\n\nSave the project as\n" + target.fsName + " ?")) {
            if (!aeDir.exists) { aeDir.create(); }
            proj.save(target);
        }
    } else {
        alert(msg);
    }
})();
